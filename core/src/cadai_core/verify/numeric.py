"""Numeric verification gate: does the built model match the numbers in the design brief?

Every check ends as passed / failed / not_checked. Something that could not be measured is
never passed. B-rep facts (volume, size, holes) come from the backend's ``Measurements`` and
``Feature`` list; everything about the inside of the solid (points, sections, walls) is
measured on the exported mesh, independent of the CAD kernel.

Mesh policy: zero-area triangles are dropped and coincident vertices merged *before* the
watertight test (a valid sphere comes out of build123d with a zero-area pole triangle and
looks open; slicers repair that). If the cleaned mesh is closed the check passes and an
informational ``mesh.degenerate_faces`` check reports how many triangles were dropped. If it
is still open, every check that needs a closed solid is ``not_checked``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np

import cadai_core.verify._mesh as _mesh  # noqa: PLR0402  (the module, not the package __init__: no import cycle)
import cadai_core.verify.messages as M
from cadai_core.backends.api import Feature, Measurements
from cadai_core.brief import DesignBrief, Hole
from cadai_core.contracts import Check, CheckStatus, GateResult, StationId

AXIS_TOL_DEG = 2.0
#: A point closer than this to the surface cannot be classified reliably on a tessellated mesh.
POINT_SURFACE_EPS_MM = 0.05
MIN_WALL_SLACK_MM = 0.1
EPS = 1e-9
OPEN_EDGES_UNIT = "açık kenar"


# ------------------------------------------------------------------ check builders


def _ok(id_: str, label: str, *, required: bool = True, **kw) -> Check:
    return Check(id=id_, label=label, status=CheckStatus.PASSED, required=required, **kw)


def _bad(id_: str, label: str, message: str, hint: str, *, either: bool = True, **kw) -> Check:
    """A failed check. The hint names both causes (wrong model, wrong brief) unless the cause
    can only be the model (``either=False``); the fix station stays BUILD."""
    required = kw.pop("required", True)
    return Check(
        id=id_,
        label=label,
        status=CheckStatus.FAILED,
        required=required,
        message=message,
        fix_hint=f"{hint} {M.text('either_way')}" if either else hint,
        fix_station=StationId.BUILD,
        waivable=False,
        **kw,
    )


def _nc(id_: str, label: str, message: str, hint: str, *, required: bool = True, **kw) -> Check:
    return Check(
        id=id_,
        label=label,
        status=CheckStatus.NOT_CHECKED,
        required=required,
        message=message,
        fix_hint=hint,
        fix_station=StationId.BUILD,
        waivable=False,
        **kw,
    )


def _lst(v) -> list[float]:
    return [round(float(c), 6) for c in v]


def _param_for(brief: DesignBrief, value: float, prefer: Sequence[str] = ()) -> str | None:
    """Name of the brief parameter whose value equals ``value`` (None if none or ambiguous)."""
    hits = [p.name for p in brief.parameters if abs(p.dim.value - value) < 1e-6]
    if len(hits) > 1 and prefer:
        hits = [h for h in hits if any(s in h for s in prefer)] or hits
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------ entry point


def verify_numeric(
    brief: DesignBrief,
    measurements: Measurements,
    features: Sequence[Feature],
    mesh_path: Path,
) -> GateResult:
    ex = brief.expectations
    cm = _mesh.load_clean(Path(mesh_path))
    checks: list[Check] = [_solids(brief, measurements)]
    checks += _watertight(cm)
    checks += _size_bbox(brief, measurements)
    mesh = cm.mesh if cm.usable else None
    why_open = M.text("not_checked_open_mesh")
    checks.append(_volume(brief, measurements, mesh is not None, why_open))
    checks += _holes(brief, features, mesh)
    checks += _points(brief, mesh)
    checks += _sections(brief, mesh)
    checks += _walls(brief, mesh)
    if ex.min_wall_mm is not None:
        checks.append(_min_wall(brief, mesh))
    return GateResult(checks=tuple(checks), summary=_summary(checks))


# ------------------------------------------------------------------ solids, mesh, size


def _solids(brief: DesignBrief, m: Measurements) -> Check:
    exp = brief.expectations.solids
    lab = M.label("solids")
    if m.solids == exp:
        return _ok("solids", lab, expected=exp, actual=m.solids, tolerance=0, unit="adet")
    return _bad(
        "solids",
        lab,
        M.text("solids_bad", exp=exp, act=m.solids),
        M.text("solids_hint", exp=exp),
        expected=exp,
        actual=m.solids,
        tolerance=0,
        unit="adet",
    )


def _watertight(cm: _mesh.CleanMesh) -> list[Check]:
    lab = M.label("mesh.watertight")
    if cm.mesh is None:
        return [
            _bad(
                "mesh.watertight",
                lab,
                M.text("mesh_unreadable", error=cm.error),
                M.text("mesh_hint"),
                either=False,
                expected=0,
                actual=None,
                tolerance=0,
                unit=OPEN_EDGES_UNIT,
            )
        ]
    if not cm.watertight:
        msg = M.text("mesh_open", open_edges=cm.open_edges, faces=len(cm.mesh.faces))
    elif not cm.consistent:
        msg = M.text("mesh_inconsistent")
    elif not cm.positive_volume:
        msg = M.text("mesh_empty")
    else:
        out = [_ok("mesh.watertight", lab, expected=0, actual=0, tolerance=0, unit=OPEN_EDGES_UNIT)]
        if cm.degenerate_removed:
            out.append(
                _ok(
                    "mesh.degenerate_faces",
                    M.label("mesh.degenerate_faces"),
                    required=False,
                    actual=cm.degenerate_removed,
                    unit="adet",
                    message=M.text("degenerate_info", n=cm.degenerate_removed),
                )
            )
        return out
    return [
        _bad(
            "mesh.watertight",
            lab,
            msg,
            M.text("mesh_hint"),
            either=False,
            expected=0,
            actual=cm.open_edges,
            tolerance=0,
            unit=OPEN_EDGES_UNIT,
        )
    ]


def _size_bbox(brief: DesignBrief, m: Measurements) -> list[Check]:
    ex = brief.expectations
    out: list[Check] = []
    for i, dim in enumerate(ex.size):
        act = m.bbox_max[i] - m.bbox_min[i]
        dev = act - dim.value
        cid, lab = f"size.{'xyz'[i]}", M.label("size", axis=M.AXES[i])
        kw = {"expected": dim.value, "actual": round(act, 6), "tolerance": dim.tol, "unit": "mm"}
        if abs(dev) <= dim.tol + EPS:
            out.append(_ok(cid, lab, **kw))
            continue
        param = _param_for(brief, dim.value, ("len", "size", "w", "d", "h", "x", "y", "z"))
        if param:
            hint = M.text(
                "size_hint_param",
                param=param,
                target=M.mm(dim.value),
                axis=M.AXES[i],
                delta=M.signed(-dev),
            )
        else:
            hint = M.text("size_hint", axis=M.AXES[i], delta=M.signed(-dev), target=M.mm(dim.value))
        msg = M.text(
            "size_bad",
            exp=M.mm(dim.value),
            act=M.mm(act),
            dev=M.signed(dev),
            tol=M.mm(dim.tol),
        )
        out.append(_bad(cid, lab, msg, hint, **kw))
    if ex.bbox_min is not None:
        dev = [m.bbox_min[i] - ex.bbox_min[i] for i in range(3)]
        tols = [d.tol for d in ex.size]
        kw = {
            "expected": _lst(ex.bbox_min),
            "actual": _lst(m.bbox_min),
            "tolerance": max(tols),
            "unit": "mm",
        }
        lab = M.label("bbox.min")
        if all(abs(dev[i]) <= tols[i] + EPS for i in range(3)):
            out.append(_ok("bbox.min", lab, **kw))
        else:
            msg = M.text(
                "bbox_bad",
                exp=M.vec(ex.bbox_min),
                act=M.vec(m.bbox_min),
                dir=M.direction(dev),
                tol=M.num(max(tols)),
            )
            hint = M.text(
                "bbox_hint",
                shift=M.shift_hint(dev),
                placement=brief.placement.description,
            )
            out.append(_bad("bbox.min", lab, msg, hint, **kw))
    return out


def _volume(brief: DesignBrief, m: Measurements, mesh_ok: bool, why: str) -> Check:
    ex = brief.expectations
    lab = M.label("volume")
    if ex.volume_mm3 is None:
        return _ok("volume", lab, required=False, actual=round(m.volume_mm3, 3), unit="mm³")
    kw = {
        "expected": ex.volume_mm3,
        "tolerance": ex.volume_tol_rel,
        "unit": "mm³",
    }
    if not mesh_ok:
        return _nc("volume", lab, why, M.text("mesh_hint"), actual=None, **kw)
    dev = m.volume_mm3 - ex.volume_mm3
    rel = dev / ex.volume_mm3
    kw["actual"] = round(m.volume_mm3, 3)
    if abs(rel) <= ex.volume_tol_rel + EPS:
        return _ok("volume", lab, **kw)
    msg = M.text(
        "volume_bad",
        exp=M.num(ex.volume_mm3),
        act=M.num(m.volume_mm3),
        dev=M.signed(dev),
        rel=M.percent(rel),
        tol=M.percent(ex.volume_tol_rel),
    )
    hint = M.text("volume_hint", why=M.text("volume_more" if dev > 0 else "volume_less"))
    return _bad("volume", lab, msg, hint, **kw)


# ------------------------------------------------------------------ holes


class _HoleFit:
    """Measured hole in the same terms as the brief."""

    def __init__(self, diameter, position, axis, depth, source, feat: Feature | None = None):
        self.diameter, self.position, self.axis, self.depth = diameter, position, axis, depth
        self.source = source  # "brep" | "mesh"
        self.feat = feat
        self.through: bool | None = feat.through if feat is not None else None
        if source != "brep" and depth is None and source in ("mesh", "mesh1"):
            self.through = True  # the axis ray left the part without meeting material


def _angle_deg(a, b) -> float:
    return math.degrees(math.acos(min(1.0, abs(float(np.dot(_mesh.unit(a), _mesh.unit(b)))))))


def _lateral_axial(point, f: Feature):
    """Lateral and axial offset of ``point`` from a feature's axis line."""
    fa = _mesh.unit(f.inward if f.inward is not None else f.axis)
    rel = np.asarray(point, float) - np.array(f.origin)
    ax = float(rel @ fa)
    return float(np.linalg.norm(rel - ax * fa)), ax, fa


def _match_features(holes: Sequence[Hole], feats: Sequence[Feature]):
    """Greedy one-to-one assignment brief hole -> B-rep bore by position and axis.

    A feature that knows its entry is measured from there (a countersunk through hole is found
    at the face it opens on, either end); an older one from its cylinder range.
    """
    pairs = []
    for i, h in enumerate(holes):
        a, p = _mesh.unit(h.axis), np.array(h.position)
        for j, f in enumerate(feats):
            if _angle_deg(a, f.axis) > 15.0:
                continue
            lat, ax, fa = _lateral_axial(p, f)
            if f.entry is not None:
                ax = float((p - np.array(f.entry)) @ fa)
                over = abs(ax)
            else:
                over = max(0.0, abs(float((p - np.array(f.origin)) @ fa)) - (f.depth_mm or 0.0) / 2)
            dist = math.hypot(lat, over)
            if dist <= max(6.0, 3 * h.diameter.value):
                flipped = float(a @ fa) < 0 if f.inward is not None else False
                pairs.append(
                    (
                        round(dist, 3),
                        round(abs(2 * (f.radius_mm or 0) - h.diameter.value), 3),
                        flipped,
                        i,
                        j,
                    )
                )
    pairs.sort()
    got: dict[int, int] = {}
    used: set[int] = set()
    for *_, i, j in pairs:
        if i not in got and j not in used:
            got[i] = j
            used.add(j)
    return got


def _fit_from_feature(h: Hole, f: Feature) -> _HoleFit:
    a, fa = _mesh.unit(h.axis), _mesh.unit(f.axis)
    if f.entry is not None and f.inward is not None:
        return _HoleFit(
            2 * (f.radius_mm or 0.0),
            np.array(f.entry),
            _mesh.unit(f.inward),
            None if f.through else f.hole_depth_mm,
            "brep",
            f,
        )
    if float(a @ fa) < 0:
        fa = -fa  # now points into the material like the brief's axis
    depth = f.depth_mm or 0.0
    origin = np.array(f.origin)
    p = np.array(h.position)
    entry = origin - fa * depth / 2
    if h.through:
        ax = float((p - origin) @ fa)
        pos = origin + fa * float(np.clip(ax, -depth / 2, depth / 2))
    else:
        pos = entry
    return _HoleFit(2 * (f.radius_mm or 0.0), pos, fa, f.depth_mm, "brep", f)


def _fit_from_mesh(h: Hole, mesh) -> _HoleFit | str:
    """Measure a hole on the mesh: circle fits on two sections normal to the axis."""
    a, p = _mesh.unit(h.axis), np.array(h.position)
    r0 = h.diameter.value / 2
    depth_known = h.depth.value if h.depth is not None else None
    # two planes normal to the axis, near the entry; thin walls need planes closer together
    pairs = (
        [(min(0.5, 0.2 * depth_known), 0.8 * depth_known)]
        if depth_known
        else [(0.5, 1.5), (0.3, 1.0), (0.2, 0.7)]
    )
    first = None  # (s1, ring) of the first entry circle found, kept if no second one follows
    chosen = None
    for s1, s2 in pairs:
        r1 = _mesh.hole_ring(mesh, p + a * s1, a, r0, h.position_tol)
        if r1 is None:
            continue
        first = first or (s1, r1)
        r2 = _mesh.hole_ring(mesh, r1[0] + a * (s2 - s1), a, r0)
        if r2 is not None:
            chosen = (s1, r1, r2)
            break
    if first is None:
        return M.text("why_no_ring")
    s1, (c1, rad1), ring2 = chosen if chosen else (first[0], first[1], None)
    axis = a
    if ring2 is not None:
        axis = _mesh.unit((ring2[0] - c1) * (1 if (ring2[0] - c1) @ a > 0 else -1))
    pos = c1 - axis * (s1 / max(float(axis @ a), 1e-6))
    depth = None
    hit = _mesh.crossings(mesh, c1, axis)
    if hit is not None and len(hit):
        depth = s1 + float(hit[0])
    return _HoleFit(2 * rad1, pos, axis, depth, "mesh" if ring2 is not None else "mesh1")


def _assign(holes: Sequence[Hole], features: Sequence[Feature]):
    """``(got, pool_all, pool)``: brief hole index -> index into ``pool_all`` (the full round
    bores ``pool``, then the partly cut cylinders a hole may still be found on)."""
    pool = [
        f
        for f in features
        if f.kind in ("cylinder_hole", "cylinder_hole_alt", "cylinder_step")
        and f.axis
        and f.radius_mm
    ]
    # a partly cut cylinder is not a hole, but a brief hole may still be found on it
    partial = [f for f in features if f.kind == "cylinder_partial" and f.axis and f.radius_mm]
    got = _match_features(holes, pool) if features else {}
    if features:
        left = [i for i in range(len(holes)) if i not in got]
        if left:
            sub = _match_features([holes[i] for i in left], partial)
            for k, j in sub.items():
                got[left[k]] = len(pool) + j
    return got, pool + partial, pool


def match_bores(holes: Sequence[Hole], features: Sequence[Feature]) -> dict[int, Feature]:
    """The B-rep bore each brief hole (by index) was matched to, the way the numeric checks
    match them. Holes without a bore are left out. Public: the visual station uses it to look
    where the model really has its holes."""
    got, pool_all, _ = _assign(holes, features)
    return {i: pool_all[j] for i, j in got.items()}


def _holes(brief: DesignBrief, features: Sequence[Feature], mesh) -> list[Check]:
    ex = brief.expectations
    holes = ex.holes
    out: list[Check] = []
    brep = len(features) > 0
    got, pool_all, pool = _assign(holes, features)
    fits: dict[int, _HoleFit | str | None] = {}
    for i, h in enumerate(holes):
        if brep:
            fits[i] = _fit_from_feature(h, pool_all[got[i]]) if i in got else None
        elif mesh is None:
            fits[i] = M.text("why_open_mesh")
        else:
            fits[i] = _fit_from_mesh(h, mesh)
    for i, h in enumerate(holes):
        out += _hole_checks(brief, h, fits[i], pool, got)
    out += _slots(brief, features, mesh)
    if brep:
        out.append(_extra_holes(brief, pool, got))
    else:
        out.append(
            _nc(
                "holes.extra",
                M.label("holes.extra"),
                M.text("extra_unmeasured"),
                M.text("hole_unmeasured_hint"),
                required=False,
            )
        )
    return out


_CONE = {"chamfer", "countersink"}


def _mouth_check(h: Hole, fit: _HoleFit) -> Check:
    """Compare the declared mouth with the one the B-rep shows at the entry."""
    m = h.mouth
    assert m is not None
    cid, lab = f"hole.{h.id}.mouth", M.label("hole.mouth", id=h.id)
    kw = {"expected": m.kind, "unit": None}
    f = fit.feat
    if f is None or f.mouth is None:
        return _nc(
            cid,
            lab,
            M.text("mouth_unmeasured", id=h.id),
            M.text("hole_unmeasured_hint"),
            required=False,
            actual=None,
            **kw,
        )
    return _mouth_compare(cid, lab, h.id, m, f, kw)


def _mouth_compare(cid, lab, ident, m, f: Feature, kw) -> Check:
    same = f.mouth == m.kind or ({f.mouth, m.kind} <= _CONE)
    shown = M.MOUTH_TR.get(f.mouth, f.mouth)
    if not same:
        msg = M.text(
            "mouth_kind_bad", id=ident, exp=M.MOUTH_TR[m.kind], act=shown, geom=_mouth_geom(f)
        )
        return _bad(cid, lab, msg, M.text("mouth_hint", id=ident), **{**kw, "actual": f.mouth})
    problems = []
    if m.diameter is not None and f.mouth_diameter is not None:
        dev = f.mouth_diameter - m.diameter.value
        if abs(dev) > m.diameter.tol + EPS:
            problems.append(
                M.text(
                    "mouth_dia_bad",
                    exp=M.num(m.diameter.value),
                    act=M.num(f.mouth_diameter),
                    tol=M.num(m.diameter.tol),
                )
            )
    if m.depth is not None and f.mouth_depth is not None:
        dev = f.mouth_depth - m.depth.value
        if abs(dev) > m.depth.tol + EPS:
            problems.append(
                M.text(
                    "mouth_depth_bad",
                    exp=M.num(m.depth.value),
                    act=M.num(f.mouth_depth),
                    tol=M.num(m.depth.tol),
                )
            )
    if (
        m.angle_deg is not None
        and f.mouth_angle_deg is not None
        and abs(f.mouth_angle_deg - m.angle_deg) > 3.0
    ):
        problems.append(
            M.text("mouth_angle_bad", exp=M.num(m.angle_deg, 1), act=M.num(f.mouth_angle_deg, 1))
        )
    if problems:
        msg = M.text("mouth_bad", id=ident, kind=M.MOUTH_TR[m.kind], list="; ".join(problems))
        return _bad(cid, lab, msg, M.text("mouth_hint", id=ident), **{**kw, "actual": f.mouth})
    return _ok(cid, lab, **{**kw, "actual": f.mouth})


def _mouth_geom(f: Feature) -> str:
    parts = []
    if f.mouth_diameter is not None:
        parts.append(f"Ø{M.num(f.mouth_diameter)}")
    if f.mouth_depth is not None:
        parts.append(f"derinlik {M.num(f.mouth_depth)} mm")
    return ", ".join(parts) or "ölçüsüz"


def _hole_checks(brief, h: Hole, fit, cyl, got) -> list[Check]:
    ids = {k: f"hole.{h.id}.{k}" for k in ("diameter", "position", "axis", "depth")}
    labs = {k: M.label(f"hole.{k}", id=h.id) for k in ids}
    want_depth = (not h.through) or h.depth is not None
    keys = ["diameter", "position", "axis"] + (["depth"] if want_depth else [])
    exp_a = _mesh.unit(h.axis)
    base = {
        "diameter": {"expected": h.diameter.value, "tolerance": h.diameter.tol, "unit": "mm"},
        "position": {"expected": _lst(h.position), "tolerance": h.position_tol, "unit": "mm"},
        "axis": {"expected": _lst(exp_a), "tolerance": AXIS_TOL_DEG, "unit": "°"},
        "depth": {
            "expected": h.depth.value if h.depth else None,
            "tolerance": h.depth.tol if h.depth else None,
            "unit": "mm",
        },
    }
    if fit is None:
        return _hole_missing(h, ids, labs, keys, base, cyl, got)
    if isinstance(fit, str):
        return [
            _nc(
                ids[k],
                labs[k],
                M.text("hole_unmeasured", id=h.id, why=fit),
                M.text("hole_unmeasured_hint"),
                **base[k],
            )
            for k in keys
        ]
    out: list[Check] = []
    # diameter
    act = fit.diameter
    dev = act - h.diameter.value
    kw = {**base["diameter"], "actual": round(act, 6)}
    if abs(dev) <= h.diameter.tol + EPS:
        out.append(_ok(ids["diameter"], labs["diameter"], **kw))
    else:
        param = _param_for(brief, h.diameter.value, ("dia", "hole", "d")) or _radius_param(
            brief, h.diameter.value
        )
        tgt = M.mm(h.diameter.value)
        hint = (
            M.text("hole_diameter_hint_param", param=param, target=tgt, id=h.id)
            if param
            else M.text("hole_diameter_hint", id=h.id, delta=M.signed(-dev), target=tgt)
        )
        msg = M.text(
            "hole_diameter_bad",
            exp=M.num(h.diameter.value),
            act=M.num(act),
            dev=M.signed(dev),
            tol=M.num(h.diameter.tol),
        )
        out.append(_bad(ids["diameter"], labs["diameter"], msg, hint, **kw))
    # position
    d = np.asarray(fit.position) - np.array(h.position)
    kw = {**base["position"], "actual": _lst(fit.position)}
    legacy = fit.feat is not None and fit.feat.entry is None
    lateral = _lateral_axial(h.position, fit.feat)[0] if legacy and fit.feat is not None else None
    if float(np.linalg.norm(d)) <= h.position_tol + EPS:
        out.append(_ok(ids["position"], labs["position"], **kw))
    elif lateral is not None and lateral <= h.position_tol + EPS:
        # the bore is where the brief puts it (its axis passes through the declared point), but
        # the B-rep gives no entry face to measure the distance along the axis from: this is
        # not a failure, it is a check that could not be made (axis, diameter and the void
        # points still guard the hole)
        out.append(
            _nc(
                ids["position"],
                labs["position"],
                M.text("position_entry_unmeasured", id=h.id, lat=M.num(lateral)),
                M.text("hole_unmeasured_hint"),
                required=False,
                **kw,
            )
        )
    else:
        msg = M.text(
            "hole_position_bad",
            id=h.id,
            exp=M.vec(h.position),
            act=M.vec(fit.position),
            dir=M.direction(d),
            tol=M.num(h.position_tol),
        )
        if fit.feat is not None and fit.feat.entry is None:
            msg += " " + M.text("position_legacy_note")
        elif fit.feat is not None and fit.feat.entry_note:
            msg += " " + M.text("position_corner_note")
        hint = M.text("hole_position_hint", id=h.id, shift=M.shift_hint(d), exp=M.vec(h.position))
        out.append(_bad(ids["position"], labs["position"], msg, hint, **kw))
    # axis
    if fit.source == "mesh1":
        out.append(
            _nc(
                ids["axis"],
                labs["axis"],
                M.text("hole_unmeasured", id=h.id, why=M.text("why_no_axis_ring")),
                M.text("hole_unmeasured_hint"),
                **base["axis"],
            )
        )
    else:
        ang = _angle_deg(fit.axis, exp_a)
        kw = {**base["axis"], "actual": _lst(fit.axis)}
        if ang <= AXIS_TOL_DEG + EPS:
            out.append(_ok(ids["axis"], labs["axis"], **kw))
        else:
            msg = M.text(
                "hole_axis_bad",
                id=h.id,
                exp=M.vec(exp_a),
                act=M.vec(fit.axis),
                dev=M.num(ang, 1),
                tol=M.num(AXIS_TOL_DEG, 1),
            )
            hint = M.text("hole_axis_hint", id=h.id, exp=M.vec(exp_a), dev=M.num(ang, 1))
            out.append(_bad(ids["axis"], labs["axis"], msg, hint, **kw))
    # depth
    if want_depth:
        out.append(_depth_check(h, fit, ids["depth"], labs["depth"], base["depth"]))
    # through (only when the brief says through: a blind brief is judged by its depth)
    if h.through:
        out.append(
            _through_check(h.id, f"hole.{h.id}.through", M.label("hole.through", id=h.id), fit)
        )
    if h.mouth is not None:
        out.append(_mouth_check(h, fit))
    return out


def _through_check(ident: str, cid: str, lab: str, fit: _HoleFit) -> Check:
    kw = {"expected": True, "unit": None}
    if fit.through is None:
        return _nc(
            cid,
            lab,
            M.text("through_unmeasured", id=ident),
            M.text("hole_unmeasured_hint"),
            required=False,
            actual=None,
            **kw,
        )
    if fit.through:
        return _ok(cid, lab, actual=True, **kw)
    return _bad(
        cid,
        lab,
        M.text("through_bad", id=ident),
        M.text("through_hint", id=ident),
        actual=False,
        **kw,
    )


def _radius_param(brief: DesignBrief, diameter: float) -> str | None:
    return _param_for(brief, diameter / 2, ("hole", "r"))


def _depth_check(h: Hole, fit: _HoleFit, cid: str, lab: str, base: dict) -> Check:
    assert h.depth is not None
    f = fit.feat
    if (
        fit.depth is None
        and f is not None
        and f.hole_depth_mm is not None
        and abs(f.hole_depth_mm - h.depth.value) <= h.depth.tol + EPS
    ):
        # a bore that opens into a wider coaxial pocket or socket is "through" by definition,
        # and its length to that opening is also what a blind spelling of the same hole gives
        return _ok(cid, lab, **{**base, "actual": round(f.hole_depth_mm, 6)})
    if fit.depth is None:  # no bottom: the hole goes all the way through
        return _bad(
            cid,
            lab,
            M.text("hole_depth_through", id=h.id, exp=M.num(h.depth.value)),
            M.text("hole_depth_through_hint", id=h.id, exp=M.num(h.depth.value)),
            **base,
            actual=None,
        )
    dev = fit.depth - h.depth.value
    kw = {**base, "actual": round(fit.depth, 6)}
    if abs(dev) <= h.depth.tol + EPS:
        return _ok(cid, lab, **kw)
    msg = M.text(
        "hole_depth_bad",
        id=h.id,
        exp=M.num(h.depth.value),
        act=M.num(fit.depth),
        tol=M.num(h.depth.tol),
    )
    hint = M.text("hole_depth_hint", id=h.id, delta=M.signed(-dev), target=M.mm(h.depth.value))
    return _bad(cid, lab, msg, hint, **kw)


def _hole_missing(h: Hole, ids, labs, keys, base, cyl, got) -> list[Check]:
    p = np.array(h.position)
    used = set(got.values())
    free = [f for j, f in enumerate(cyl) if j not in used] or list(cyl)
    if free:
        near = min(
            free,
            key=lambda f: float(np.linalg.norm(p - np.array(f.origin))),
        )
        dist = float(np.linalg.norm(p - np.array(near.origin)))
        nearest = M.text(
            "hole_missing_nearest",
            pos=M.vec(near.origin),
            dia=M.num(2 * (near.radius_mm or 0)),
            axis=M.vec(_mesh.unit(near.axis)),
            dist=M.num(dist),
        )
    else:
        nearest = M.text("hole_missing_none")
    msg = M.text(
        "hole_missing",
        id=h.id,
        dia=M.num(h.diameter.value),
        pos=M.vec(h.position),
        axis=M.vec(_mesh.unit(h.axis)),
        nearest=nearest,
    )
    hint = M.text(
        "hole_missing_hint",
        id=h.id,
        dia=M.num(h.diameter.value),
        pos=M.vec(h.position),
        axis=M.vec(_mesh.unit(h.axis)),
    )
    return [_bad(ids[k], labs[k], msg, hint, actual=None, **base[k]) for k in keys]


def _line_key(f: Feature) -> tuple:
    fa, o = _mesh.unit(f.axis), np.array(f.origin)
    if fa[int(np.argmax(np.abs(fa)))] < 0:
        fa = -fa
    base = o - float(o @ fa) * fa
    return (*np.round(fa, 3).tolist(), *np.round(base, 1).tolist())


def _extra_holes(brief: DesignBrief, cyl: Sequence[Feature], got: dict[int, int]) -> Check:
    """Full round holes the brief does not list.

    Only 360 degree bores count (slot ends, grooves and fillets never reach this list). Unless
    the brief says ``features_exhaustive`` this is a warning, not a gate: the model may carry
    a hole the brief forgot as easily as the other way round.
    """
    lab = M.label("holes.extra")
    ex = brief.expectations
    matched = [cyl[j] for j in got.values() if j < len(cyl)]
    matched_lines = {_line_key(m) for m in matched}
    slot_axes = [s for s in ex.slots]
    extra: dict[tuple, Feature] = {}
    for f in cyl:
        if f.kind != "cylinder_hole":
            continue
        fa, o = _mesh.unit(f.axis), np.array(f.origin)
        # steps of a counterbored/countersunk hole share the matched hole's axis line
        same_line = (
            any(
                _angle_deg(fa, m.axis) <= 1.0
                and float(np.linalg.norm(np.cross(o - np.array(m.origin), fa))) <= 0.1
                for m in matched
            )
            or _line_key(f) in matched_lines
        )
        if same_line:
            continue
        key = _line_key(f)
        if key not in extra or (f.radius_mm or 0) > (extra[key].radius_mm or 0):
            extra[key] = f
    del slot_axes
    n_exp = len(ex.holes)
    if not extra:
        return _ok("holes.extra", lab, expected=0, actual=0, tolerance=0, unit="adet")
    found = list(extra.values())
    items = ", ".join(
        M.text(
            "extra_item",
            dia=M.num(2 * (f.radius_mm or 0)),
            pos=M.vec(f.entry or f.origin),
            axis=M.vec(_mesh.unit(f.inward if f.inward is not None else f.axis)),
        )
        for f in found[:4]
    )
    strict = ex.features_exhaustive
    msg = M.text("extra_bad", n_exp=n_exp, n_extra=len(found), list=items)
    msg += " " + M.text("extra_main_cavity") + " " + M.text("extra_two_causes")
    return _bad(
        "holes.extra",
        lab,
        msg,
        M.text("extra_hint") + " " + M.text("extra_main_cavity_hint"),
        required=strict,
        expected=0,
        actual=len(found),
        tolerance=0,
        unit="adet",
    )


# ------------------------------------------------------------------ slots


def _match_slots(slots, feats: Sequence[Feature]) -> dict[int, int]:
    pairs = []
    for i, s in enumerate(slots):
        c = np.array(s.centre_point)
        a = _mesh.unit(s.axis)
        for j, f in enumerate(feats):
            if _angle_deg(a, f.axis) > 15.0:
                continue
            lat, ax, fa = _lateral_axial(c, f)
            if f.entry is not None:
                ax = float((c - np.array(f.entry)) @ fa)
                over = abs(ax)
            else:
                over = max(0.0, abs(float((c - np.array(f.origin)) @ fa)) - (f.depth_mm or 0.0) / 2)
            dist = math.hypot(lat, over)
            if dist <= max(8.0, s.overall_length):
                pairs.append(
                    (round(dist, 3), round(abs(2 * (f.radius_mm or 0) - s.width.value), 3), i, j)
                )
    pairs.sort()
    got: dict[int, int] = {}
    used: set[int] = set()
    for _, _, i, j in pairs:
        if i not in got and j not in used:
            got[i] = j
            used.add(j)
    return got


def _slots(brief: DesignBrief, features: Sequence[Feature], mesh) -> list[Check]:
    slots = brief.expectations.slots
    if not slots:
        return []
    from ._rect import match_rect, rect_checks, rect_features

    feats = [f for f in features if f.kind in ("slot", "slot_alt") and f.axis and f.radius_mm]
    rects = rect_features(features)
    brep = len(features) > 0
    oblong = [(i, s) for i, s in enumerate(slots) if s.shape == "oblong"]
    rect = [(i, s) for i, s in enumerate(slots) if s.shape == "rect"]
    got = _match_slots([s for _, s in oblong], feats) if brep else {}
    got_rect = match_rect([s for _, s in rect], rects) if brep else {}
    by_index: dict[int, list[Check]] = {}
    for k, (i, s) in enumerate(oblong):
        by_index[i] = _slot_checks(s, feats[got[k]] if k in got else None, brep, feats)
    for k, (i, s) in enumerate(rect):
        by_index[i] = rect_checks(
            s, rects[got_rect[k]] if k in got_rect else None, brep, rects, feats
        )
    return [c for i in range(len(slots)) for c in by_index[i]]


def _slot_checks(s, f: Feature | None, brep: bool, feats) -> list[Check]:
    sid = s.id
    keys = ["width", "length", "position", "direction"] + (
        ["depth"] if (not s.through) or s.depth is not None else []
    )
    ids = {k: f"slot.{sid}.{k}" for k in keys}
    labs = {k: M.label(f"slot.{k}", id=sid) for k in keys}
    centre = np.array(s.centre_point)
    ldir = np.array(s.long_direction)
    base = {
        "width": {"expected": s.width.value, "tolerance": s.width.tol, "unit": "mm"},
        "length": {
            "expected": s.overall_length,
            "tolerance": s.length.tol if s.length else s.width.tol,
            "unit": "mm",
        },
        "position": {"expected": _lst(centre), "tolerance": s.position_tol, "unit": "mm"},
        "direction": {"expected": _lst(ldir), "tolerance": AXIS_TOL_DEG, "unit": "°"},
        "depth": {
            "expected": s.depth.value if s.depth else None,
            "tolerance": s.depth.tol if s.depth else None,
            "unit": "mm",
        },
    }
    if not brep:
        return [
            _nc(
                ids[k],
                labs[k],
                M.text("slot_unmeasured", id=sid),
                M.text("hole_unmeasured_hint"),
                **base[k],
            )
            for k in keys
        ]
    if f is None:
        near = ""
        if feats:
            n = min(
                feats, key=lambda g: float(np.linalg.norm(np.array(g.entry or g.origin) - centre))
            )
            near = M.text(
                "slot_nearest",
                pos=M.vec(n.entry or n.origin),
                w=M.num(2 * (n.radius_mm or 0)),
                length=M.num(n.length_mm or 0),
            )
        msg = M.text(
            "slot_missing",
            id=sid,
            w=M.num(s.width.value),
            length=M.num(s.overall_length),
            pos=M.vec(centre),
            near=near,
        )
        hint = M.text("slot_missing_hint", id=sid, pos=M.vec(centre))
        return [_bad(ids[k], labs[k], msg, hint, actual=None, **base[k]) for k in keys]
    out: list[Check] = []
    width = 2 * (f.radius_mm or 0.0)
    if abs(width - s.width.value) <= s.width.tol + EPS:
        out.append(_ok(ids["width"], labs["width"], **base["width"], actual=round(width, 6)))
    else:
        msg = M.text(
            "slot_width_bad",
            id=sid,
            exp=M.num(s.width.value),
            act=M.num(width),
            tol=M.num(s.width.tol),
        )
        out.append(
            _bad(
                ids["width"],
                labs["width"],
                msg,
                M.text("slot_width_hint", id=sid, target=M.mm(s.width.value)),
                **base["width"],
                actual=round(width, 6),
            )
        )
    length = f.length_mm or 0.0
    ltol = base["length"]["tolerance"]
    if abs(length - s.overall_length) <= ltol + EPS:
        out.append(_ok(ids["length"], labs["length"], **base["length"], actual=round(length, 6)))
    else:
        msg = M.text(
            "slot_length_bad",
            id=sid,
            exp=M.num(s.overall_length),
            act=M.num(length),
            tol=M.num(ltol),
        )
        out.append(
            _bad(
                ids["length"],
                labs["length"],
                msg,
                M.text("slot_length_hint", id=sid, target=M.mm(s.overall_length)),
                **base["length"],
                actual=round(length, 6),
            )
        )
    entry = np.array(f.entry if f.entry is not None else f.origin)
    d = entry - centre
    if f.entry is None:  # older worker: only the cylinder range, so ignore the axial part
        d = d - float(d @ _mesh.unit(f.axis)) * _mesh.unit(f.axis)
    if float(np.linalg.norm(d)) <= s.position_tol + EPS:
        out.append(_ok(ids["position"], labs["position"], **base["position"], actual=_lst(entry)))
    else:
        msg = M.text(
            "slot_position_bad",
            id=sid,
            exp=M.vec(centre),
            act=M.vec(entry),
            dir=M.direction(d),
            tol=M.num(s.position_tol),
        )
        out.append(
            _bad(
                ids["position"],
                labs["position"],
                msg,
                M.text("slot_position_hint", id=sid, shift=M.shift_hint(d), exp=M.vec(centre)),
                **base["position"],
                actual=_lst(entry),
            )
        )
    fdir = _mesh.unit(f.direction or (1.0, 0.0, 0.0))
    ang = _angle_deg(fdir, ldir)
    if ang <= AXIS_TOL_DEG + EPS:
        out.append(_ok(ids["direction"], labs["direction"], **base["direction"], actual=_lst(fdir)))
    else:
        msg = M.text(
            "slot_direction_bad",
            id=sid,
            exp=M.vec(ldir),
            act=M.vec(fdir),
            dev=M.num(ang, 1),
            tol=M.num(AXIS_TOL_DEG, 1),
        )
        out.append(
            _bad(
                ids["direction"],
                labs["direction"],
                msg,
                M.text("slot_direction_hint", id=sid, exp=M.vec(ldir)),
                **base["direction"],
                actual=_lst(fdir),
            )
        )
    if "depth" in keys:
        fit = _HoleFit(
            width,
            entry,
            np.array(f.inward or f.axis),
            None if f.through else f.hole_depth_mm,
            "brep",
            f,
        )
        hole_like = type("H", (), {"id": sid, "depth": s.depth})()
        c = _depth_check(hole_like, fit, ids["depth"], labs["depth"], base["depth"])  # type: ignore[arg-type]
        out.append(c)
    if s.through:
        fit = _HoleFit(width, entry, np.array(f.axis), None, "brep", f)
        out.append(_through_check(sid, f"slot.{sid}.through", M.label("slot.through", id=sid), fit))
    if s.mouth is not None:
        kw = {"expected": s.mouth.kind, "unit": None}
        cid, lab = f"slot.{sid}.mouth", M.label("slot.mouth", id=sid)
        if f.mouth is None:
            out.append(
                _nc(
                    cid,
                    lab,
                    M.text("mouth_unmeasured", id=sid),
                    M.text("hole_unmeasured_hint"),
                    required=False,
                    actual=None,
                    **kw,
                )
            )
        else:
            out.append(_mouth_compare(cid, lab, sid, s.mouth, f, kw))
    return out


# ------------------------------------------------------------------ points, sections, walls


def _points(brief: DesignBrief, mesh) -> list[Check]:
    ex = brief.expectations
    out: list[Check] = []
    for key, pts, want_inside in (
        ("solid", ex.solid_points, True),
        ("void", ex.void_points, False),
    ):
        if not pts:
            continue
        agg_id, agg_lab = f"points.{key}", M.label(f"points.{key}")
        if mesh is None:
            out.append(
                _nc(
                    agg_id,
                    agg_lab,
                    M.text("points_unmeasured", n=len(pts)),
                    M.text("mesh_hint"),
                )
            )
            continue
        inside = _mesh.points_inside(mesh, pts)
        bad = [i for i in range(len(pts)) if bool(inside[i]) != want_inside]
        dist = _mesh.surface_distance(mesh, [pts[i] for i in bad]) if bad else []
        # a point on the surface cannot be classified on a tessellated mesh
        near = {i for i, dd in zip(bad, dist, strict=True) if dd < POINT_SURFACE_EPS_MM}
        n_ok = len(pts) - len(bad)
        if not bad:
            out.append(
                _ok(
                    agg_id,
                    agg_lab,
                    expected=len(pts),
                    actual=n_ok,
                    message=M.text("points_all_ok", n=len(pts)),
                )
            )
        elif n_ok:
            out.append(
                _ok(
                    agg_id,
                    agg_lab,
                    expected=len(pts),
                    actual=n_ok,
                    message=M.text("points_some_ok", ok=n_ok, n=len(pts)),
                )
            )
        for i, dd in zip(bad, dist, strict=True):
            cid, lab = f"{key}.{i + 1}", M.label(key, n=i + 1)
            kw = {
                "expected": M.INSIDE if want_inside else M.OUTSIDE,
                "actual": M.OUTSIDE if want_inside else M.INSIDE,
                "tolerance": POINT_SURFACE_EPS_MM,
                "unit": "mm",
            }
            if i in near:
                out.append(
                    _nc(
                        cid,
                        lab,
                        M.text("point_ambiguous", pos=M.vec(pts[i]), dist=M.num(float(dd))),
                        M.text("point_ambiguous_hint"),
                        **kw,
                    )
                )
            else:
                out.append(
                    _bad(
                        cid,
                        lab,
                        M.text(f"{key}_point_bad", pos=M.vec(pts[i]), dist=M.num(float(dd))),
                        M.text(f"{key}_point_hint"),
                        **kw,
                    )
                )
    return out


def _sections(brief: DesignBrief, mesh) -> list[Check]:
    out: list[Check] = []
    for s in brief.expectations.sections:
        cid, lab = f"section.{s.id}", M.label("section", id=s.id)
        kw = {"expected": s.area_mm2, "tolerance": s.tol_rel, "unit": "mm²"}
        if mesh is None:
            out.append(
                _nc(cid, lab, M.text("section_unmeasured"), M.text("mesh_hint"), **kw, actual=None)
            )
            continue
        area, bound = _mesh.section_area(mesh, s.point, s.normal)
        kw["actual"] = round(area, 4)
        dev = area - s.area_mm2
        rel = dev / s.area_mm2
        # a coarse STL loses area on curves: widen the tolerance by what that can explain
        if abs(dev) <= s.tol_rel * s.area_mm2 + bound + EPS:
            out.append(_ok(cid, lab, **kw))
            continue
        why = M.text("section_more" if dev > 0 else "section_less")
        hint = M.text("section_hint", why=why, point=M.vec(s.point), normal=M.vec(s.normal))
        if area <= 0:
            msg = M.text("section_empty", exp=M.num(s.area_mm2))
        else:
            msg = M.text(
                "section_bad",
                exp=M.num(s.area_mm2),
                act=M.num(area),
                dev=M.signed(dev),
                rel=M.percent(rel),
                tol=M.percent(s.tol_rel),
            )
            if bound > 0.0005 * s.area_mm2:
                msg += " " + M.text("section_uncertainty", bound=M.num(bound))
        out.append(_bad(cid, lab, msg, hint, **kw))
    return out


def _walls(brief: DesignBrief, mesh) -> list[Check]:
    out: list[Check] = []
    for w in brief.expectations.walls:
        cid, lab = f"wall.{w.id}", M.label("wall", id=w.id)
        kw = {"expected": w.thickness.value, "tolerance": w.thickness.tol, "unit": "mm"}
        if mesh is None:
            out.append(
                _nc(cid, lab, M.text("wall_unmeasured"), M.text("mesh_hint"), **kw, actual=None)
            )
            continue
        t = _mesh.wall_thickness(mesh, w.origin, w.direction)
        if t is None:
            msg = M.text(
                "wall_miss",
                origin=M.vec(w.origin),
                dir=M.vec(_mesh.unit(w.direction)),
                exp=M.num(w.thickness.value),
            )
            out.append(_bad(cid, lab, msg, M.text("wall_hint_miss"), **kw, actual=None))
            continue
        kw["actual"] = round(t, 4)
        dev = t - w.thickness.value
        if abs(dev) <= w.thickness.tol + EPS:
            out.append(_ok(cid, lab, **kw))
            continue
        msg = M.text(
            "wall_bad",
            exp=M.num(w.thickness.value),
            act=M.num(t),
            dev=M.signed(dev),
            tol=M.num(w.thickness.tol),
        )
        param = _param_for(brief, w.thickness.value, ("wall", "thick", "t"))
        tgt = M.mm(w.thickness.value)
        hint = (
            M.text("wall_hint_param", param=param, target=tgt, id=w.id, delta=M.signed(-dev))
            if param
            else M.text("wall_hint", id=w.id, delta=M.signed(-dev), target=tgt)
        )
        out.append(_bad(cid, lab, msg, hint, **kw))
    return out


def _min_wall(brief: DesignBrief, mesh) -> Check:
    exp = brief.expectations.min_wall_mm
    assert exp is not None
    lab = M.label("min_wall")
    kw = {"expected": exp, "tolerance": MIN_WALL_SLACK_MM, "unit": "mm"}
    if mesh is None:
        return _nc(
            "min_wall",
            lab,
            M.text("min_wall_unmeasured", why=M.text("not_checked_open_mesh")),
            M.text("mesh_hint"),
            required=False,
            actual=None,
            **kw,
        )
    t = _mesh.min_wall(mesh)
    if t is None:
        return _nc(
            "min_wall",
            lab,
            M.text("min_wall_unmeasured", why=M.text("why_no_samples")),
            M.text("mesh_hint"),
            required=False,
            actual=None,
            **kw,
        )
    kw["actual"] = round(t, 4)
    if t >= exp - MIN_WALL_SLACK_MM:
        return _ok("min_wall", lab, **kw)
    msg = M.text("min_wall_bad", act=M.num(t), exp=M.num(exp), tol=M.num(MIN_WALL_SLACK_MM))
    return _bad("min_wall", lab, msg, M.text("min_wall_hint", exp=M.num(exp), act=M.num(t)), **kw)


# ------------------------------------------------------------------ summary


def _summary(checks: Sequence[Check]) -> str:
    counted = [c for c in checks if c.id != "mesh.degenerate_faces"]
    n = len(counted)
    bad = [c for c in counted if c.status is CheckStatus.FAILED]
    nc = [c for c in counted if c.status is CheckStatus.NOT_CHECKED]
    if not bad and not nc:
        return M.text("summary_ok", n=n)
    show = (bad + nc)[:3]
    labels = ", ".join(c.label for c in show)
    rest = len(bad) + len(nc) - len(show)
    if rest > 0:
        labels += M.text("summary_more", k=rest)
    if bad and nc:
        return M.text(
            "summary_bad_nc", n=n, bad=M.poss(len(bad)), nc=M.poss(len(nc)), labels=labels
        )
    if bad:
        return M.text("summary_bad", n=n, bad=M.poss(len(bad)), labels=labels)
    return M.text("summary_nc", n=n, nc=M.poss(len(nc)), labels=labels)
