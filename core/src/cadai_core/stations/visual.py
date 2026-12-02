"""VISUAL_VERIFY station: the AI looks at renders of the real model and says what it sees.

Every attempt renders the model it is about to judge and derives a checklist from the brief.
WHICH views are rendered follows the checklist: each hole, slot and cavity is a target, the
renderer reports which views really show it (from its own depth buffer), and the smallest set
of views that covers every target is drawn (a second or third contact sheet when four views are
not enough, a cut through the axis for what sits inside). What no view can show is not asked
as a mandatory item. The AI answers with a verdict that names the render it looked at; an item
may be answered ``ok: "unseen"``, which is not a failure: the station then renders views aimed
at that feature and asks again for those items only (``visual_followup``). Nothing is taken
on faith:

* a checklist item the verdict does not mention is ``not_checked`` and blocks the gate, so the
  AI cannot skip part of the list;
* a verdict about an older render is not evidence about this model: the station asks again;
* after two failed attempts in one run the AI is no longer asked. The station asks the USER
  whether to go on. "Continue" never passes the gate; it makes the blocking checks waivable so
  that the user can accept them, with a reason, in the app (R11). A human is the only way past.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import struct
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

import numpy as np
import trimesh
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

import cadai_core.stations._text_y as T
import cadai_core.stations._views as V
from cadai_core.backends.api import (
    CustomView,
    Feature,
    GeometryBackend,
    RenderRequest,
    View,
)
from cadai_core.brief import DesignBrief, Hole
from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Question,
    StationId,
    StationOutcome,
    StationStatus,
    WorkKind,
    WorkRequest,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.verify._mesh import load_clean, ray_hits
from cadai_core.verify.messages import num
from cadai_core.verify.numeric import match_bores

from ._brief_io import load_brief
from ._visual_extra import ITEM_ID as OTHER_FEATURES_ID
from ._visual_extra import other_features_texts, unlisted_features
from .build import load_built

log = logging.getLogger(__name__)

WORK_ID = "visual_verdict"
FOLLOWUP_ID = "visual_followup"
UNSEEN = "unseen"
#: Hole axes within this angle of a coordinate axis are "along" it; within it of each other
#: they are one group. Looser than a real drill's error, tighter than a designed tilt.
AXIS_TOL_DEG = 3.0
MAX_SIDE_PX = 1092  # one full image in the standard vision tier (docs/research/06, section 2)
MAX_FAILURES = 2
MAX_INSTRUCTION_CHARS = 1200
MAX_DEPTH_CUTS = 4  # section views drawn only to show the depth of blind features
RENDER_ID_RE = re.compile(r"^rv_[0-9a-f]{10}$")
#: A void point counts as a cavity when material closes it in at least this many of the six axis
#: directions (a closed shell: 6; a pocket open to one side: 5; the open corner of an L: 2).
ENCLOSED_MIN_DIRS = 4
_TILT = (0.017, 0.011)  # keeps an axis ray off mesh edges and triangle diagonals
_AXIS_NAMES = {(0, 1): "pos_x", (0, -1): "neg_x", (1, 1): "pos_y", (1, -1): "neg_y"}


# --------------------------------------------------------------------------- verdict schema


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class VerdictItem(_Strict):
    item: str = Field(min_length=1, max_length=80)
    #: true, false, or "unseen": the feature is not visible in the views; not a failure
    ok: StrictBool | Literal["unseen"]
    note: str = Field(default="", max_length=1000)


class VerdictIssue(_Strict):
    what: str = Field(min_length=1, max_length=500)
    where: str = Field(default="", max_length=200)
    severity: Literal["blocking", "minor"]


class Verdict(_Strict):
    """The AI's verdict (the JSON it submits as ``visual_verdict``)."""

    render_id: str = Field(min_length=1, max_length=64)
    matches: StrictBool
    items: tuple[VerdictItem, ...] = ()
    issues: tuple[VerdictIssue, ...] = ()


def parse_verdict(text: str) -> tuple[Verdict | None, str | None]:
    """``(verdict, None)`` or ``(None, why it is unusable)``. A markdown fence is tolerated."""
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        return Verdict.model_validate_json(body), None
    except ValidationError as exc:
        err = exc.errors()[0]
        where = ".".join(str(p) for p in err["loc"]) or "verdict"
        return None, f"{where}: {err['msg']}"


# --------------------------------------------------------------------------- checklist


@dataclass(frozen=True)
class ChecklistItem:
    id: str
    en: str  # shown to the AI
    tr: str  # shown to the user
    #: keys of the ``_views.Target``s whose visibility this item depends on
    targets: tuple[str, ...] = ()
    #: False when no view can show the feature: the item is asked as optional and reported
    required: bool = True
    #: "s1:bottom, s2:cut h2": where to look (filled from the view plan)
    where: str = ""


_AXES = (
    ("pos_x", (1.0, 0.0, 0.0)),
    ("neg_x", (-1.0, 0.0, 0.0)),
    ("pos_y", (0.0, 1.0, 0.0)),
    ("neg_y", (0.0, -1.0, 0.0)),
    ("pos_z", (0.0, 0.0, 1.0)),
    ("neg_z", (0.0, 0.0, -1.0)),
)
_COS_TOL = math.cos(math.radians(AXIS_TOL_DEG))


def _axis_name(unit_axis: tuple[float, float, float]) -> str | None:
    """The coordinate direction ``unit_axis`` points along (within the tolerance), else None."""
    best = max(_AXES, key=lambda a: V.dot(a[1], unit_axis))
    return best[0] if V.dot(best[1], unit_axis) >= _COS_TOL else None


def _dir_text(direction: str) -> tuple[str, str]:
    sign = "+" if direction.startswith("pos") else "-"
    axis = direction[-1].upper()
    return f"{sign}{axis}", f"{sign}{axis}"


def _oblique_text(a: tuple[float, float, float]) -> tuple[str, str]:
    """Describe a tilted axis by the angle from its nearest coordinate axis and the lean."""
    name, base = max(_AXES, key=lambda x: V.dot(x[1], a))
    dom = _dir_text(name)[0]
    angle = math.degrees(math.acos(max(-1.0, min(1.0, V.dot(base, a)))))
    side = [a[i] - V.dot(base, a) * base[i] for i in range(3)]
    reach = max(abs(c) for c in side) or 1.0
    lean = "/".join(
        f"{'+' if side[i] > 0 else '-'}{'XYZ'[i]}" for i in range(3) if abs(side[i]) >= 0.35 * reach
    )
    vec = f"({a[0]:.2f}, {a[1]:.2f}, {a[2]:.2f})"
    return (
        f"{angle:.0f} deg from {dom}, leaning toward {lean} (axis {vec})",
        f"{dom} yönünden {angle:.0f}° sapmış, {lean} tarafına yatık (eksen {vec})",
    )


@dataclass(frozen=True)
class HoleGroup:
    id: str
    en: str
    tr: str
    members: tuple[str, ...]  # hole ids


#: Fewer holes always have lines that meet somewhere; three or more that all meet one axis
#: are a radial pattern.
MIN_RADIAL = 3
_RADIAL_RESIDUAL_MM = 0.5  # how far a radial hole's line may pass from the common axis


def _radial_fit(members: list[Any], k: int) -> tuple[float, float] | None:
    """The point where the lines of ``members`` (axes square to coordinate axis ``k``) meet the
    plane's common axis, or None when they do not all meet it. 2D least squares in the plane
    square to axis ``k``."""
    i, j = [c for c in range(3) if c != k]
    rows, rhs = [], []
    for h in members:
        a = (float(h.axis[i]), float(h.axis[j]))
        n = math.hypot(*a)
        if n < 1e-9:
            return None
        nx, ny = -a[1] / n, a[0] / n  # normal of the line in that plane
        rows.append((nx, ny))
        rhs.append(nx * float(h.position[i]) + ny * float(h.position[j]))
    m = np.array(rows)
    if np.linalg.matrix_rank(m, tol=0.2) < 2:
        return None  # all parallel: not a radial pattern
    sol, *_ = np.linalg.lstsq(m, np.array(rhs), rcond=None)
    if float(np.max(np.abs(m @ sol - np.array(rhs)))) > _RADIAL_RESIDUAL_MM:
        return None
    return float(sol[0]), float(sol[1])


def _blind_note(members: list[Any], by_id: dict[str, Any]) -> tuple[str, str]:
    blind = [by_id[m] for m in members if not getattr(by_id[m], "through", True)]
    if not blind:
        return "", ""
    depths = sorted(
        {round(h.depth.value, 2) for h in blind if getattr(h, "depth", None) is not None}
    )
    ds = ", ".join(f"{d:g}" for d in depths)
    en = f"; {len(blind)} blind" + (f" (depth {ds} mm: read it in the section view)" if ds else "")
    tr = f"; {len(blind)} kör" + (f" (derinlik {ds} mm: kesit görünümünde okunur)" if ds else "")
    return en, tr


def group_holes(holes: tuple[Any, ...]) -> list[HoleGroup]:
    """Holes by drilling direction. Axes within ``AXIS_TOL_DEG`` of a coordinate axis are
    along it; holes square to a coordinate axis whose lines all meet one common axis are
    radial (the sleeve's cross holes); the rest are oblique and share a group when within the
    tolerance of each other."""
    by_id = {h.id: h for h in holes}
    aligned: dict[str, list[str]] = {}
    oblique: list[tuple[tuple[float, float, float], list[str]]] = []
    for h in holes:
        try:
            axis = V.unit(h.axis)
        except ValueError:
            axis = (0.0, 0.0, -1.0)
        name = _axis_name(axis)
        if name is not None:
            aligned.setdefault(name, []).append(h.id)
            continue
        for rep, members in oblique:
            if V.dot(rep, axis) >= _COS_TOL:
                members.append(h.id)
                break
        else:
            oblique.append((axis, [h.id]))
    radial: list[tuple[int, tuple[float, float], list[str]]] = []
    left = [(rep, list(m)) for rep, m in oblique]
    for k in (2, 0, 1):  # about Z first, then X, Y
        cands = [(rep, m) for rep, m in left if abs(rep[k]) <= math.sin(math.radians(AXIS_TOL_DEG))]
        ids = [x for _, m in cands for x in m]
        fit = _radial_fit([by_id[x] for x in ids], k) if len(ids) >= MIN_RADIAL else None
        if fit is not None:
            radial.append((k, fit, ids))
            left = [(rep, m) for rep, m in left if (rep, m) not in cands]
    groups = []
    for name, members in aligned.items():
        en, tr = _dir_text(name)
        n = len(members)
        b_en, b_tr = _blind_note(members, by_id)
        groups.append(
            HoleGroup(
                f"holes_{name}",
                f"{n} hole(s) drilled along {en}{b_en}",
                f"{n} delik {tr} yönünde{b_tr}",
                tuple(members),
            )
        )
    for k, centre, members in radial:
        n = len(members)
        axis_name = "XYZ"[k]
        b_en, b_tr = _blind_note(members, by_id)
        at = f"({centre[0] + 0.0:.1f}, {centre[1] + 0.0:.1f})"
        groups.append(
            HoleGroup(
                f"holes_radial_{axis_name.lower()}",
                f"{n} hole(s) drilled radially (square to the {axis_name} axis through {at}; "
                f"not oblique){b_en}",
                f"{n} delik radyal (eksene dik; {axis_name} eksenine dik, {at} etrafında){b_tr}",
                tuple(members),
            )
        )
    for k, (rep, members) in enumerate(left, start=1):
        en, tr = _oblique_text(rep)
        n = len(members)
        b_en, b_tr = _blind_note(members, by_id)
        gid = "holes_oblique" if k == 1 else f"holes_oblique_{k}"
        groups.append(
            HoleGroup(
                gid,
                f"{n} hole(s) drilled along an oblique axis: {en}{b_en}",
                f"{n} delik eğik eksende: {tr}{b_tr}",
                tuple(members),
            )
        )
    return groups


def _in_a_hole(point: tuple[float, float, float], holes: tuple[Hole, ...]) -> bool:
    """True if the probe point lies on a hole's axis line (the brief puts probes in holes)."""
    for h in holes:
        a = h.axis
        norm = sum(c * c for c in a) ** 0.5
        if norm == 0:
            continue
        d = [point[i] - h.position[i] for i in range(3)]
        along = sum(d[i] * a[i] for i in range(3)) / norm
        perp = sum((d[i] - along * a[i] / norm) ** 2 for i in range(3)) ** 0.5
        if perp <= h.diameter.value / 2 + 0.5:
            return True
    return False


def enclosure_count(mesh: trimesh.Trimesh, point: tuple[float, float, float]) -> int:
    """In how many of the six axis directions a ray from ``point`` meets the surface."""
    origin = np.asarray(point, float)
    dirs = []
    for k in range(3):
        e1, e2 = np.eye(3)[(k + 1) % 3], np.eye(3)[(k + 2) % 3]
        for sign in (1.0, -1.0):
            d = np.eye(3)[k] * sign + _TILT[0] * e1 + _TILT[1] * e2
            dirs.append(d / np.linalg.norm(d))
    hits = ray_hits(mesh, np.tile(origin, (6, 1)), np.array(dirs))
    return sum(1 for h in hits if len(h) > 0)


def cavity_anchor(
    brief: DesignBrief, mesh: trimesh.Trimesh | None
) -> tuple[float, float, float] | None:
    """A point to cut the section through, or None when the part has no real cavity.

    A cavity is expected when the brief states ``walls`` or has a void point (not a hole probe)
    that the measured model encloses on at least ``ENCLOSED_MIN_DIRS`` sides. A void point in
    open space between two wings is not a cavity. Without a usable mesh only ``walls`` decide.
    """
    ex = brief.expectations
    if mesh is not None:
        for p in ex.void_points:
            if not _in_a_hole(p, ex.holes) and enclosure_count(mesh, p) >= ENCLOSED_MIN_DIRS:
                return p
    return ex.walls[0].origin if ex.walls else None


def _slots(ex: Any) -> tuple[Any, ...]:
    """Slots, when the brief model has them (a later addition: read defensively)."""
    return tuple(getattr(ex, "slots", None) or ())


def _hole_target(item_ids: tuple[str, ...], h: Any, f: Feature | None = None) -> V.Target | None:
    """The target of a brief hole. Where the hole REALLY is comes from the model's own bore
    (``f``: the B-rep feature the numeric check matches the hole to: its entry point, inward
    axis, radius and length); the brief only says which bore this is. A hole without a matching
    bore (or an older feature list) falls back to what the brief declares."""
    try:
        axis = V.unit(h.axis)
        radius = h.diameter.value / 2
        depth = h.depth.value if getattr(h, "depth", None) is not None else None
        point = tuple(float(c) for c in h.position)
    except (AttributeError, ValueError, TypeError):
        return None
    if f is not None:
        real = _bore_geometry(f, point, axis)
        if real is not None:
            point, axis, radius, depth = real
    return V.Target(
        h.id,
        item_ids,
        point,  # type: ignore[arg-type]
        axis,
        max(radius, 0.05),
        float(depth) if depth else max(3 * radius, 4.0),
        blind=not getattr(h, "through", True),
    )


def _bore_geometry(
    f: Feature, brief_point: tuple[float, ...], brief_axis: V.Vec
) -> tuple[tuple[float, float, float], V.Vec, float, float | None] | None:
    """``(entry point, inward axis, radius, length)`` of a B-rep bore, or None."""
    try:
        if f.radius_mm is None:
            return None
        if f.entry is not None and f.inward is not None:
            length = f.hole_depth_mm if f.hole_depth_mm is not None else f.depth_mm
            return (
                tuple(float(c) for c in f.entry),  # type: ignore[return-value]
                V.unit(f.inward),
                float(f.radius_mm),
                float(length) if length else None,
            )
        # no entry in the B-rep (a hole in a curved face, a partly cut cylinder): the ends of
        # its cylinder; the end nearest to the brief's entry is the mouth
        axis = V.unit(f.axis or brief_axis)
        half = (f.depth_mm or 0.0) / 2
        centre = np.asarray(f.origin, float)
        a_end, b_end = centre - np.asarray(axis) * half, centre + np.asarray(axis) * half
        p = np.asarray(brief_point, float)
        entry, far = (
            (a_end, b_end)
            if np.linalg.norm(p - a_end) <= np.linalg.norm(p - b_end)
            else (b_end, a_end)
        )
        inward = far - entry
        inward = V.unit(tuple(inward)) if np.linalg.norm(inward) > 1e-6 else brief_axis
        return tuple(float(c) for c in entry), inward, float(f.radius_mm), f.depth_mm or None  # type: ignore[return-value]
    except (ValueError, TypeError):
        return None


def _slot_target(slot: Any) -> V.Target | None:
    """A slot (oblong hole or rectangular window) is probed at its centre, with half its width
    as the opening."""
    try:
        if slot.centers is not None:
            a, b = slot.centers
            point = tuple((float(a[i]) + float(b[i])) / 2 for i in range(3))
        else:
            point = tuple(float(c) for c in slot.position)
        axis = V.unit(slot.axis)
        radius = slot.width.value / 2
        depth = slot.depth.value if slot.depth is not None else None
    except (AttributeError, ValueError, TypeError):
        return None
    return V.Target(
        slot.id,
        ("slot_count",),
        point,  # type: ignore[arg-type]
        axis,
        max(radius, 0.05),
        float(depth) if depth else max(3 * radius, 4.0),
        blind=not getattr(slot, "through", True),
    )


def _depth_cuts(targets: tuple[V.Target, ...]) -> dict[str, str]:
    """For blind targets: key -> key of the look-alike whose section view shows its depth. One
    section per distinct (radius, depth, direction), at most ``MAX_DEPTH_CUTS``."""
    reps: dict[tuple, str] = {}
    out: dict[str, str] = {}
    for t in targets:
        if not t.blind or t.inward is None:
            continue
        key = (round(t.radius, 2), round(t.depth, 2), *(round(c, 1) for c in t.inward))
        if key not in reps and len(reps) >= MAX_DEPTH_CUTS:
            continue
        out[t.key] = reps.setdefault(key, t.key)
    return out


def build_targets(
    brief: DesignBrief,
    mesh: trimesh.Trimesh | None = None,
    features: tuple[Feature, ...] = (),
) -> tuple[V.Target, ...]:
    """Every feature the checklist asks about, with the items that depend on it. Hole targets
    stand where the model's own bores are (``features``), not where the brief says."""
    ex = brief.expectations
    targets: list[V.Target] = []
    group_of = {m: g.id for g in group_holes(tuple(ex.holes)) for m in g.members}
    try:
        bores = match_bores(tuple(ex.holes), features) if features else {}
    except Exception:
        log.warning("hole matching failed; targets follow the brief", exc_info=True)
        bores = {}
    for i, h in enumerate(ex.holes):
        t = _hole_target(("hole_count", group_of[h.id]), h, bores.get(i))
        if t is not None:
            targets.append(t)
    for sl in _slots(ex):
        t = _slot_target(sl)
        if t is not None:
            targets.append(t)
    anchor = cavity_anchor(brief, mesh)
    if anchor is not None:
        targets.append(V.Target("cavity", ("cavity",), anchor, None, 0.0, 0.0))
    return tuple(targets)


def build_checklist(
    brief: DesignBrief,
    *,
    with_photo: bool = False,
    mesh: trimesh.Trimesh | None = None,
    plan: V.Plan | None = None,
    features: tuple[Feature, ...] = (),
    texts: tuple[str, ...] = (),
    unlisted: int = 0,
) -> tuple[ChecklistItem, ...]:
    """What the AI must confirm in the renders, derived from the brief (and, for cavities, the
    measured ``mesh``). Ids are stable. With a view ``plan`` each feature item says where to
    look, and an item whose feature no view can show becomes optional. ``texts`` are the user's
    own text inputs: features they name that the brief does not list get the general item
    ``other_features`` (see ``_visual_extra``)."""
    ex = brief.expectations
    sx, sy, sz = (d.value for d in ex.size)
    items = [
        ChecklistItem("shape", f"overall shape: {brief.title}", f"Genel biçim: {brief.title}"),
        ChecklistItem(
            "proportions",
            f"proportions X x Y x Z = {sx:g} x {sy:g} x {sz:g} mm",
            f"Oranlar: {num(sx)} x {num(sy)} x {num(sz)} mm",
        ),
        ChecklistItem(
            "placement",
            "placement: axis directions (X red, Y green, Z blue) and the face on Z=0; "
            f"mm are numeric. Brief: {brief.placement.description}",
            "Yerleşim: eksen yönleri ve hangi yüzün Z=0'da durduğu "
            f"(mutlak konum sayısal doğrulamada). Özet: {brief.placement.description}",
        ),
    ]
    targets = {t.key: t for t in build_targets(brief, mesh, features)}
    if ex.holes:
        n = len(ex.holes)
        items.append(
            ChecklistItem(
                "hole_count",
                f"hole count: {n}",
                f"Delik sayısı: {n}",
                tuple(t.key for t in targets.values() if "hole_count" in t.items),
            )
        )
        for g in group_holes(tuple(ex.holes)):
            items.append(ChecklistItem(g.id, g.en, g.tr, g.members))
    slot_keys = tuple(t.key for t in targets.values() if "slot_count" in t.items)
    if slot_keys:
        n = len(slot_keys)
        if any(getattr(x, "shape", "oblong") == "rect" for x in _slots(ex)):
            items.append(
                ChecklistItem(
                    "slot_count", f"slot / window count: {n}", f"Yuva sayısı: {n}", slot_keys
                )
            )
        else:
            items.append(
                ChecklistItem(
                    "slot_count", f"slot count: {n}", f"Uzun delik sayısı: {n}", slot_keys
                )
            )
    if "cavity" in targets:
        items.append(
            ChecklistItem(
                "cavity",
                "inner cavity / pocket / wall thickness visible in the section sheet",
                "İç boşluk, cep ya da et kalınlığı (kesit görünümü)",
                ("cavity",),
            )
        )
    extra = other_features_texts(brief, features, texts, unlisted)
    if extra is not None:
        items.append(ChecklistItem(OTHER_FEATURES_ID, extra[0], extra[1]))
    if with_photo:
        items.append(
            ChecklistItem(
                "input_photo",
                "overall similarity to the user's input photo(s)",
                "Girdi fotoğrafıyla genel benzerlik",
            )
        )
    return apply_plan(tuple(items), plan)


def apply_plan(items: tuple[ChecklistItem, ...], plan: V.Plan | None) -> tuple[ChecklistItem, ...]:
    """Attach "where to look" to the feature items; optional when a feature cannot be shown."""
    if plan is None or plan.legacy:
        return items
    out = []
    for it in items:
        if not it.targets:
            out.append(it)
            continue
        hidden = [k for k in it.targets if k in plan.unseeable]
        if hidden:
            out.append(replace(it, required=False))
            continue
        seen: list[str] = []
        for k in it.targets:
            for sheet_no, name in plan.refs.get(k, ()):
                ref = f"s{sheet_no}:{name}"
                if ref not in seen:
                    seen.append(ref)
        out.append(replace(it, where=", ".join(seen[:3])))
    return tuple(out)


# --------------------------------------------------------------------------- helpers


def _png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as fh:
        head = fh.read(24)
    return struct.unpack(">II", head[16:24]) if head[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0)


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _check(
    cid: str, label: str, status: CheckStatus, *, message=None, hint=None, fix=None, waivable=False
):
    if status is CheckStatus.PASSED:
        return Check(id=cid, label=label, status=status)
    return Check(
        id=cid,
        label=label,
        status=status,
        message=message,
        fix_hint=hint,
        fix_station=fix,
        waivable=waivable,
    )


def _as_view(spec: V.ViewSpec) -> View | None:
    """The named ``View`` of a standard view spec, or None (never raises)."""
    try:
        return View(spec.name)
    except ValueError:
        return None


def _followup_plan(
    sheets: tuple[V.Sheet, ...], renders: list[Artifact], targets: tuple[V.Target, ...]
) -> V.Plan:
    """Where each target is shown in the follow-up sheets (its axis view and its cut)."""
    refs = {
        t.key: tuple(
            (r.meta["index"], name)
            for r in renders
            for name in r.meta["views"]
            if name in (f"axis {t.key}", f"cut {t.key}")
        )
        for t in targets
    }
    return V.Plan(sheets, refs, ())


def _ref_text(refs: tuple[tuple[int, str], ...]) -> str:
    return ", ".join(f"s{n}:{name}" for n, name in refs)


def _feature_line(t: V.Target, plan: V.Plan | None, prefix: str = "") -> str:
    where = ""
    if plan is not None and not plan.legacy:
        if t.key in plan.unseeable:
            where = "; no view shows it (numeric check only)"
        elif plan.refs.get(t.key):
            where = f"; look: {_ref_text(plan.refs[t.key])}"
        else:
            where = "; no extra view was drawn for it (too many features): use the first sheets"
    if t.is_cavity:
        p = t.point
        return f"- cavity: section through ({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f}){where}"
    p, a = t.point, t.inward or (0.0, 0.0, 0.0)
    return (
        f"- {prefix}{t.key}: Ø{2 * t.radius:.4g} mm, opening at "
        f"({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f}), axis into the part "
        f"({a[0]:.2f}, {a[1]:.2f}, {a[2]:.2f}){where}"
    )


def checklist_markdown(
    checklist: tuple[ChecklistItem, ...],
    renders: list[Artifact],
    render_id: str,
    targets: tuple[V.Target, ...],
    plan: V.Plan | None,
    *,
    title: str = "Visual checklist",
) -> str:
    """The full checklist the AI reads (``checklist.md``): per item what to look for, in which
    sheet and view, and where each feature sits. The work request names only the ids, so no
    line of this is ever cut."""
    by_key = {t.key: t for t in targets}
    lines = [
        f"# {title} (render_id {render_id})",
        "",
        "Open a sheet with `line {action:'view', run_id, artifact_id}`. `s1:iso` = sheet 1, "
        + "view `iso`. Answer every id below in `items` of your verdict.",
        "",
        "## Sheets",
    ]
    for r in renders:
        lines.append(
            f"- s{r.meta['index']}: {r.id} ({r.meta.get('file', r.path)}): "
            + ", ".join(r.meta["views"])
        )
    for it in checklist:
        lines += ["", f"## {it.id}" + ("" if it.required else " (optional)"), f"look for: {it.en}"]
        if it.targets:
            if not it.required:
                lines.append(
                    "no view shows it: answer unseen or ok:true if you can tell; numeric check covers it"
                )
            elif it.where:
                lines.append(f"where: {it.where}")
            for k in it.targets:
                if k in by_key:
                    lines.append(_feature_line(by_key[k], plan))
        else:
            lines.append("where: any sheet")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- the station


class VisualVerifyStation(Station):
    id = StationId.VISUAL_VERIFY

    def __init__(
        self,
        backend: GeometryBackend,
        *,
        max_side_px: int = MAX_SIDE_PX,
        max_failures: int = MAX_FAILURES,
    ) -> None:
        self._backend = backend
        self._max_side_px = max_side_px
        self._max_failures = max_failures
        self._plans: dict[tuple, V.Plan] = {}

    # ------------------------------------------------------------------ the view plan

    @staticmethod
    def _user_texts(ctx: StationContext) -> tuple[str, ...]:
        """The user's own text inputs (what they wrote), best effort and bounded."""
        out: list[str] = []
        for a in ctx.inputs():
            if a.kind is not ArtifactKind.INPUT_TEXT:
                continue
            try:
                out.append(ctx.artifact_path(a).read_text("utf-8")[:6000])
            except (OSError, ValueError):
                continue
        return tuple(out[:5])

    @staticmethod
    def _measured_items(
        ctx: StationContext, checklist: tuple[ChecklistItem, ...]
    ) -> frozenset[str]:
        """Items whose every target feature has a PASSED numeric check (hole, slot, section,
        point or wall): only then may "unseen twice" turn an item optional."""
        latest = ctx.run.station(StationId.NUMERIC_VERIFY).latest
        done = [
            c.id
            for c in (latest.gate.checks if latest is not None and latest.gate else ())
            if c.status is CheckStatus.PASSED
        ]

        def covered(key: str) -> bool:
            if key == "cavity":
                return any(c.startswith(("points.", "section.", "wall.", "min_wall")) for c in done)
            return any(c.startswith((f"hole.{key}.", f"slot.{key}.")) for c in done)

        return frozenset(
            it.id for it in checklist if it.targets and all(covered(k) for k in it.targets)
        )

    def _can_probe(self) -> bool:
        flag = getattr(self._backend, "supports_render_sheet", None)
        if flag is not None:
            return bool(flag)
        return callable(getattr(self._backend, "render_sheet", None))

    def _probe(
        self,
        stl: Path,
        views: list[V.ViewSpec],
        probes: list[dict[str, Any]],
        cell: int,
    ) -> tuple[dict[str, dict[str, list[int]]], dict[str, float]]:
        data = self._backend.render_sheet(  # type: ignore[attr-defined]
            stl,
            None,
            [v.job() for v in views],
            max_side_px=self._max_side_px,
            probes=probes,
            report_cell=cell,
        )
        return data.get("visible", {}), data.get("ppm", {})

    def _plan(self, stl: Path, sha: str, targets: tuple[V.Target, ...]) -> V.Plan:
        """The views to show: probed against the real render, cached per model."""
        key = (sha, tuple((t.key, t.point, t.inward, t.radius) for t in targets))
        if key in self._plans:
            return self._plans[key]
        has_cavity = any(t.is_cavity for t in targets)
        if not self._can_probe() or not targets:
            plan = (
                V.legacy_plan(has_cavity)
                if (has_cavity or not self._can_probe())
                else V.Plan(
                    (V.Sheet("overview", tuple(V.standard_view(n) for n in V.BASELINE)),), {}
                )
            )
            if not targets and self._can_probe():
                self._plans[key] = plan
            return plan
        cell = self._max_side_px // 2
        probes = V.probes_for(targets)
        try:
            std = [V.standard_view(n) for n in (*V.BASELINE, *V.EXTRA_STANDARD)]
            results, ppm = self._probe(stl, std, probes, cell)
            candidates: list[tuple[V.ViewSpec, bool]] = [(v, False) for v in std]
            open_targets = [
                t
                for t in targets
                if not any(V.sees(t, v, results, ppm, cut=False) for v in std if not t.is_cavity)
            ]
            extra: list[V.ViewSpec] = []
            for t in open_targets:
                axis = t.axis_view()
                if axis is not None and len(extra) < 6:
                    extra.append(axis)
            cut_for = _depth_cuts(targets)
            wanted = {t.key: t for t in open_targets}
            for t in targets:  # a blind feature's depth is read in its own section
                if t.key in set(cut_for.values()):
                    wanted.setdefault(t.key, t)
            cuts = [(v, True) for t in wanted.values() for v in t.cut_views()][:10]
            if extra or cuts:
                views2 = extra + [v for v, _ in cuts]
                more, ppm2 = self._probe(stl, views2, probes, cell)
                results = {**results, **more}
                ppm = {**ppm, **ppm2}
                candidates += [(v, False) for v in extra] + cuts
            plan = V.plan_views(targets, candidates, results, ppm, cut_for)
        except Exception:  # noqa: BLE001 - no probe answer: show the plain views, ask everything
            return V.legacy_plan(has_cavity)
        self._plans[key] = plan
        return plan

    # ------------------------------------------------------------------ rendering

    def _draw_sheets(
        self,
        ctx: StationContext,
        sheets: tuple[V.Sheet, ...],
        stl: Path,
        render_id: str,
        anchor: tuple[float, float, float] | None,
        prefix: str = "",
        first_index: int = 1,
    ) -> list[Artifact]:
        out = []
        for i, sheet in enumerate(sheets):
            ctx.progress(f"Görünümler çiziliyor ({sheet.name})", 0.2 + 0.3 * min(i, 1))
            index = first_index + i
            file = f"{prefix}sheet{index}_{sheet.name.replace(' ', '_')}.png"
            path = ctx.attempt_dir / file
            views = [
                replace(v, section=(anchor, v.section[1]))
                if (
                    v.section is not None and anchor is not None and v.section[0] == (0.0, 0.0, 0.0)
                )
                else v
                for v in sheet.views
            ]
            if self._can_probe():
                self._backend.render_sheet(
                    stl, path, [v.job() for v in views], max_side_px=self._max_side_px
                )
            else:
                self._render_without_probes(stl, path, sheet, views, anchor)
            w, h = _png_size(path)
            meta = {
                "render_id": render_id,
                "sheet": sheet.name,
                "index": index,
                "file": file,
                "views": [v.name for v in sheet.views],
                "width": w,
                "height": h,
            }
            out.append(ctx.add_artifact(path, ArtifactKind.RENDER, meta))
        return out

    def _render_without_probes(
        self,
        stl: Path,
        path: Path,
        sheet: V.Sheet,
        views: list[V.ViewSpec],
        anchor: tuple[float, float, float] | None,
    ) -> None:
        """A backend with no ``render_sheet``: named views as such, every other view (along an
        axis, a cut, a close-up) as a ``RenderRequest.custom_views`` entry. A view name is
        never parsed back into a ``View``: the station keeps the spec it made."""
        named: list[View] = []
        custom: list[CustomView] = []
        for v in views:
            enum = _as_view(v) if v.standard and v.section is None and v.focus is None else None
            if enum is not None:
                named.append(enum)
                continue
            custom.append(
                CustomView(
                    name=v.name[:40],
                    direction=v.toward,
                    up=v.up,
                    section=v.section,
                    focus=v.focus,
                )
            )
        plane = (anchor, (0.0, 1.0, 0.0)) if sheet.name == "section" and anchor else None
        if plane is not None and custom:
            plane = None  # per-view cuts of the custom views; a plane would cut the others twice
        self._backend.render(
            stl,
            path,
            RenderRequest(
                views=tuple(named),
                custom_views=tuple(custom),
                max_side_px=self._max_side_px,
                section_plane=plane,
                show_dimensions=True,
            ),
        )

    # ------------------------------------------------------------------ the AI's work request

    def _write_checklist(
        self,
        ctx: StationContext,
        renders: list[Artifact],
        checklist: tuple[ChecklistItem, ...],
        render_id: str,
        targets: tuple[V.Target, ...],
        plan: V.Plan | None,
        *,
        name: str = "checklist.md",
        title: str = "Visual checklist",
    ) -> Artifact:
        path = ctx.attempt_dir / name
        path.write_text(
            checklist_markdown(checklist, renders, render_id, targets, plan, title=title),
            encoding="utf-8",
        )
        return ctx.add_artifact(
            path,
            ArtifactKind.REPORT,
            {"role": "visual_checklist", "render_id": render_id, "file": name},
        )

    def _request(
        self,
        ctx: StationContext,
        renders: list[Artifact],
        photos: list[Artifact],
        checklist: tuple[ChecklistItem, ...],
        render_id: str,
        stale: str | None,
        report: Artifact,
    ) -> StationOutcome:
        sheets = "; ".join(
            f"sheet {r.meta['index']} {r.id} ({', '.join(r.meta['views'])})" for r in renders
        )
        if photos:
            sheets += "; input photo(s) " + ", ".join(p.id for p in photos)
        required = ", ".join(c.id for c in checklist if c.required)
        optional = ", ".join(c.id for c in checklist if not c.required)
        text = (
            (
                f"Your last verdict was for an older render {stale}; judge the current one.\n"
                if stale
                else ""
            )
            + f"Judge the model renders. render_id: {render_id}.\n"
            f"Look with line {{action:'view', run_id:'{ctx.run.id}', artifact_id}}: {sheets}.\n"
            f"READ THE CHECKLIST FIRST: line view artifact_id={report.id} (what to look for, "
            "which sheet and view, where each feature is).\n"
            f"Item ids, one entry in items for each: {required}."
            + (f" Optional (no view shows them): {optional}." if optional else "")
            + '\nok:true/false; unsure means ok:false; ok:"unseen" when the named view does not '
            "show the feature: no failure, I add views.\n"
            "Submit JSON as work_id visual_verdict: "
            '{"render_id","matches":bool,"items":[{"item","ok","note"}],'
            '"issues":[{"what","where","severity":"blocking|minor"}]}. '
            "Guide first: project {action:'guide', topic:'visual_verdict'}."
        )
        if len(text) > MAX_INSTRUCTION_CHARS:
            # the prose is the only thing that may give way; the item ids never do
            text = (
                f"render_id: {render_id}. Sheets (line view): {sheets}. READ THE CHECKLIST: "
                f"line view artifact_id={report.id}. Item ids: {required}."
                + (f" Optional: {optional}." if optional else "")
                + ' Submit work_id visual_verdict JSON {"render_id","matches","items":'
                '[{"item","ok":true|false|"unseen","note"}],"issues":[]}.'
            )
        if len(text) > MAX_INSTRUCTION_CHARS:
            raise ValueError("visual work request does not fit 1200 characters")
        work = WorkRequest(id=WORK_ID, kind=WorkKind.VISUAL_VERDICT, instructions=text)
        return StationOutcome(work=(work,), artifacts=(*renders, report))

    def _followup_request(
        self,
        ctx: StationContext,
        renders: list[Artifact],
        items: list[ChecklistItem],
        followup_id: str,
        stale: str | None,
        base: list[Artifact],
        report: Artifact,
    ) -> StationOutcome:
        sheets = "; ".join(
            f"sheet {r.meta['index']} {r.id} ({', '.join(r.meta['views'])})" for r in renders
        )
        ids = ", ".join(i.id for i in items)
        text = (
            (f"Your last follow-up was for an older request {stale}.\n" if stale else "")
            + f'Follow-up: you answered "unseen" for: {ids}. These are NOT failures. I drew '
            "views looking down each feature's axis and close cuts through it.\n"
            f"Look with line {{action:'view', run_id:'{ctx.run.id}', artifact_id}}: {sheets}.\n"
            f"Which view shows what: line view artifact_id={report.id}.\n"
            f"Submit JSON as work_id {FOLLOWUP_ID} with render_id {followup_id}: "
            '{"render_id","matches":bool,"items":[{"item","ok","note"}],"issues":[]} '
            'for these items only. ok:true or false if you can see it now; ok:"unseen" again '
            "if not (it is then reported as not checked, not as a failure)."
        )
        if len(text) > MAX_INSTRUCTION_CHARS:
            raise ValueError("visual follow-up request does not fit 1200 characters")
        work = WorkRequest(id=FOLLOWUP_ID, kind=WorkKind.VISUAL_VERDICT, instructions=text)
        return StationOutcome(work=(work,), artifacts=tuple(base + renders + [report]))

    # ------------------------------------------------------------------ evaluation

    @staticmethod
    def _evaluate(
        verdict: Verdict,
        checklist: tuple[ChecklistItem, ...],
        waivable: bool,
        unseen_final: frozenset[str] = frozenset(),
        measured: frozenset[str] | None = None,
    ) -> list[Check]:
        """``measured``: the checklist items whose feature the numeric gate really measured
        (None: all of them). An item the AI could not see twice stays a mandatory check unless
        the numbers cover it: otherwise nothing at all would have looked at that feature."""
        B, S = StationId.BUILD, StationId.VISUAL_VERIFY
        failed, nc = CheckStatus.FAILED, CheckStatus.NOT_CHECKED
        checks = [_check("visual.verdict.valid", T.LABEL_VERDICT_VALID, CheckStatus.PASSED)]
        for item in checklist:
            label = f"{T.LABEL_ITEMS}: {item.tr}"
            cid = f"visual.items.{item.id}"
            given = [i for i in verdict.items if i.item == item.id]
            bad = [i for i in given if i.ok is False]
            unseen = [i for i in given if i.ok == UNSEEN]
            seen_by_numbers = measured is None or item.id in measured
            optional = (not item.required) or (item.id in unseen_final and seen_by_numbers)
            if optional:
                # no view can show it, or the AI could not see it twice: not a mandatory check
                if bad and not unseen_final.intersection({item.id}):
                    notes = " ".join(i.note for i in bad if i.note)
                    checks.append(
                        Check(
                            id=cid,
                            label=label,
                            status=failed,
                            required=False,
                            message=T.item_failed(item.tr, notes),
                        )
                    )
                elif given and not unseen and item.id not in unseen_final:
                    checks.append(_check(cid, label, CheckStatus.PASSED))
                else:
                    msg = (
                        T.item_unseen(item.tr)
                        if unseen or item.id in unseen_final
                        else (T.item_not_visible(item.tr))
                    )
                    checks.append(
                        Check(id=cid, label=label, status=nc, required=False, message=msg)
                    )
                continue
            if not given:
                checks.append(
                    _check(
                        cid,
                        label,
                        nc,
                        message=(
                            T.item_unseen_blocking(item.tr)
                            if item.id in unseen_final
                            else T.item_not_checked(item.tr)
                        ),
                        hint=T.ITEM_NOT_CHECKED_HINT,
                        fix=S,
                        waivable=waivable,
                    )
                )
            elif bad:
                notes = " ".join(i.note for i in bad if i.note)
                checks.append(
                    _check(
                        cid,
                        label,
                        failed,
                        message=T.item_failed(item.tr, notes),
                        hint=T.item_failed_hint(item.tr, notes),
                        fix=B,
                        waivable=waivable,
                    )
                )
            elif unseen:
                checks.append(
                    _check(
                        cid,
                        label,
                        failed,
                        message=T.item_unseen_blocking(item.tr),
                        hint=T.ITEM_NOT_CHECKED_HINT,
                        fix=S,
                        waivable=waivable,
                    )
                )
            else:
                checks.append(_check(cid, label, CheckStatus.PASSED))
        blocking = [i for i in verdict.issues if i.severity == "blocking"]
        minor = [i for i in verdict.issues if i.severity == "minor"]

        def listing(issues: list[VerdictIssue]) -> str:
            return "; ".join(f"{i.what} ({i.where})" if i.where else i.what for i in issues)

        if blocking:
            checks.append(
                _check(
                    "visual.issues",
                    T.LABEL_ISSUES,
                    failed,
                    message=T.issues_blocking(listing(blocking)),
                    hint=T.ISSUES_HINT,
                    fix=B,
                    waivable=waivable,
                )
            )
        else:
            checks.append(_check("visual.issues", T.LABEL_ISSUES, CheckStatus.PASSED))
        if minor:
            checks.append(
                Check(
                    id="visual.minor",
                    label=T.LABEL_MINOR,
                    status=failed,
                    required=False,
                    message=T.issues_minor(listing(minor)),
                )
            )
        checks.append(
            _check("visual.matches", T.LABEL_MATCHES, CheckStatus.PASSED)
            if verdict.matches
            else _check(
                "visual.matches",
                T.LABEL_MATCHES,
                failed,
                message=T.MATCHES_FAILED,
                hint=T.MATCHES_HINT,
                fix=B,
                waivable=waivable,
            )
        )
        return checks

    @staticmethod
    def _gate(checks: list[Check]) -> GateResult:
        required = [c for c in checks if c.required]
        bad = [c for c in required if c.status is not CheckStatus.PASSED]
        return GateResult(checks=tuple(checks), summary=T.visual_summary(len(bad), len(required)))

    # ------------------------------------------------------------------ run

    @staticmethod
    def _history(ctx: StationContext):
        """The attempts before the running one."""
        attempts = ctx.run.station(StationId.VISUAL_VERIFY).attempts
        if attempts and attempts[-1].status is StationStatus.RUNNING:
            attempts = attempts[:-1]
        return attempts

    def _fresh(self, ctx: StationContext, submission: Artifact) -> bool:
        """Is this submission still waiting to be read? One that an attempt already judged (the
        gate passed or failed on it, or the station crashed on it) is spent, and so is one
        that a later attempt asked for again (a ``retry`` or ``rerun`` must not read it a
        second time and fail the same way): the AI is asked afresh."""
        work_id = submission.meta.get("work_id")
        return not any(
            a.attempt > submission.attempt
            and (a.gate is not None or a.error is not None or any(w.id == work_id for w in a.work))
            for a in self._history(ctx)
        )

    def _rerun_without_answer(self, ctx: StationContext, verdict: Artifact) -> bool:
        """The last attempt asked for a follow-up (about ``verdict``) and the station runs again
        with no new answer to it: that is a ``retry`` / ``rerun`` (or an ``advance`` with
        nothing to say). The verdict is then spent too: new renders, and the AI is asked again.
        A verdict handed in after that request is a new one, not this case."""
        history = self._history(ctx)
        last = history[-1] if history else None
        if last is None or not any(w.id == FOLLOWUP_ID for w in last.work):
            return False
        if verdict.attempt >= last.attempt:
            return False
        answer = ctx.submission(FOLLOWUP_ID)
        return answer is None or answer.attempt < last.attempt

    def run(self, ctx: StationContext) -> StationOutcome:
        brief = load_brief(ctx)
        built = load_built(ctx)
        render_id = "rv_" + built.stl.sha256[:10]
        photos = [a for a in ctx.inputs() if a.kind is ArtifactKind.INPUT_IMAGE]
        stl_path = ctx.artifact_path(built.stl)
        clean = load_clean(stl_path)
        mesh = clean.mesh if clean.usable else None
        targets = build_targets(brief, mesh, built.features)
        plan = self._plan(stl_path, built.stl.sha256, targets)
        checklist = build_checklist(
            brief,
            with_photo=bool(photos),
            mesh=mesh,
            plan=plan,
            features=built.features,
            texts=self._user_texts(ctx),
            unlisted=unlisted_features(ctx.run),
        )
        anchor = cavity_anchor(brief, mesh)
        if plan.legacy and anchor is not None:
            plan = V.Plan(  # the legacy cut sheet needs the anchor in its views
                plan.sheets, plan.refs, plan.unseeable, legacy=True
            )
        renders = self._draw_sheets(ctx, plan.sheets, stl_path, render_id, anchor)
        report = self._write_checklist(ctx, renders, checklist, render_id, targets, plan)

        failures = sum(
            1
            for a in ctx.run.station(self.id).attempts
            if a.status is StationStatus.FAILED and a.gate is not None
        )
        waivable = False
        continuing = False
        if failures >= self._max_failures:
            answer = ctx.answers.get(T.VISUAL_QUESTION_ID, "").strip().casefold()
            if answer.startswith("durdur"):
                stop = _check(
                    "visual.stopped",
                    T.LABEL_STOPPED,
                    CheckStatus.FAILED,
                    message=T.STOPPED_MESSAGE,
                    hint=T.STOPPED_HINT,
                )
                return StationOutcome(
                    gate=GateResult(checks=(stop,), summary=T.STOPPED_MESSAGE),
                    artifacts=(*renders, report),
                )
            if not answer.startswith("devam"):
                question = Question(
                    id=T.VISUAL_QUESTION_ID,
                    text=T.VISUAL_ASK_TEXT,
                    options=(T.VISUAL_CONTINUE, T.VISUAL_STOP),
                )
                return StationOutcome(questions=(question,), artifacts=(*renders, report))
            waivable = continuing = True  # "continue" only lets the user accept the blocking checks

        submission = ctx.submission(WORK_ID)
        # a verdict an earlier attempt already judged is not read again, except when the user
        # has just said "continue": then it is the very verdict the waiver is about
        if (
            submission is not None
            and not continuing
            and (not self._fresh(ctx, submission) or self._rerun_without_answer(ctx, submission))
        ):
            submission = None
        if submission is None:
            return self._request(ctx, renders, photos, checklist, render_id, None, report)
        verdict, problem = parse_verdict(ctx.artifact_path(submission).read_text("utf-8"))
        if verdict is None:
            bad = _check(
                "visual.verdict.valid",
                T.LABEL_VERDICT_VALID,
                CheckStatus.FAILED,
                message=T.verdict_invalid(problem or ""),
                hint=T.VERDICT_HINT,
                fix=self.id,
                waivable=waivable,
            )
            return StationOutcome(gate=self._gate([bad]), artifacts=(*renders, report))
        if verdict.render_id != render_id:
            if RENDER_ID_RE.fullmatch(verdict.render_id):  # an older render of an older model
                return self._request(
                    ctx, renders, photos, checklist, render_id, verdict.render_id, report
                )
            bad = _check(
                "visual.verdict.valid",
                T.LABEL_VERDICT_VALID,
                CheckStatus.FAILED,
                message=T.verdict_invalid(
                    f"render_id {verdict.render_id!r} is not a render id; use {render_id}"
                ),
                hint=T.VERDICT_HINT,
                fix=self.id,
                waivable=waivable,
            )
            return StationOutcome(gate=self._gate([bad]), artifacts=(*renders, report))

        # "unseen" is not a failure: aim views at those features and ask about them again
        by_id = {c.id: c for c in checklist}
        asked = [
            by_id[i.item]
            for i in verdict.items
            if i.ok == UNSEEN
            and i.item in by_id
            and by_id[i.item].targets
            and by_id[i.item].required
        ]
        asked = list({c.id: c for c in asked}.values())
        asked = [
            c for c in asked if not any(i.ok is False for i in verdict.items if i.item == c.id)
        ]
        unseen_final: frozenset[str] = frozenset()
        extra: list[Check] = []
        if asked:
            outcome, verdict, unseen_final, extra = self._followup(
                ctx,
                verdict,
                submission,
                asked,
                targets,
                stl_path,
                render_id,
                anchor,
                [*renders, report],
                continuing,
            )
            if outcome is not None:
                return outcome
        measured = self._measured_items(ctx, checklist)
        checks = self._evaluate(verdict, checklist, waivable, unseen_final, measured) + extra
        return StationOutcome(gate=self._gate(checks), artifacts=(*renders, report))

    def _followup(
        self,
        ctx: StationContext,
        verdict: Verdict,
        submission: Artifact,
        asked: list[ChecklistItem],
        targets: tuple[V.Target, ...],
        stl_path: Path,
        render_id: str,
        anchor: tuple[float, float, float] | None,
        base: list[Artifact],
        continuing: bool,
    ) -> tuple[StationOutcome | None, Verdict, frozenset[str], list[Check]]:
        """Second look at what the AI could not see. Returns ``(outcome, verdict, unseen,
        report)``: an outcome means "ask again"; otherwise the merged verdict, the items that
        stayed unseen and extra (never required) checks that report what could not be done.
        The follow-up id depends on the first verdict, so an old answer never counts. Whatever
        goes wrong while drawing the extra views, the items are reported as not checked and
        the run goes on: the station never dies on its own views."""
        followup_id = (
            "rv_" + hashlib.sha256(f"{render_id}:{submission.id}".encode()).hexdigest()[:10]
        )
        wanted = {k for c in asked for k in c.targets}
        picked = tuple(t for t in targets if t.key in wanted)
        try:
            sheets = V.followup_sheets(picked)
            first = 1 + max((r.meta["index"] for r in base if "index" in r.meta), default=0)
            renders = self._draw_sheets(
                ctx, sheets, stl_path, followup_id, anchor, prefix="followup_", first_index=first
            )
        except Exception as exc:
            log.warning("follow-up views could not be drawn: %s", exc, exc_info=True)
            ids = frozenset(c.id for c in asked)
            note = Check(
                id="visual.followup",
                label=T.LABEL_FOLLOWUP,
                status=CheckStatus.NOT_CHECKED,
                required=False,
                message=T.followup_failed(", ".join(c.tr for c in asked), type(exc).__name__),
            )
            merged = Verdict(
                render_id=verdict.render_id,
                matches=verdict.matches,
                items=tuple(i for i in verdict.items if i.item not in ids),
                issues=verdict.issues,
            )
            return None, merged, ids, [note]
        report = self._write_checklist(
            ctx,
            renders,
            tuple(asked),
            followup_id,
            picked,
            _followup_plan(sheets, renders, picked),
            name="followup_checklist.md",
            title="Follow-up checklist",
        )
        answer = ctx.submission(FOLLOWUP_ID)
        if answer is not None and not continuing and not self._fresh(ctx, answer):
            answer = None
        second, _ = (
            parse_verdict(ctx.artifact_path(answer).read_text("utf-8")) if answer else (None, None)
        )
        if second is None or second.render_id != followup_id:
            stale = (
                second.render_id
                if second is not None and RENDER_ID_RE.fullmatch(second.render_id)
                else None
            )
            out = self._followup_request(ctx, renders, asked, followup_id, stale, base, report)
            return out, verdict, frozenset(), []
        asked_ids = {c.id for c in asked}
        merged = [i for i in verdict.items if i.item not in asked_ids]
        final: set[str] = set()
        for cid in asked_ids:
            again = [i for i in second.items if i.item == cid]
            if not again:
                continue  # left out: counts as not checked (a mandatory failure)
            if any(i.ok is False for i in again) or all(i.ok is True for i in again):
                merged += again
            else:
                final.add(cid)
        merged_verdict = Verdict(
            render_id=verdict.render_id,
            matches=verdict.matches and second.matches,
            items=tuple(merged),
            issues=verdict.issues + tuple(second.issues),
        )
        return None, merged_verdict, frozenset(final), []
