"""Station 2, ANALYSIS: turn the user's inputs into a verified, user-approved DesignBrief.

The AI writes the brief (a ``design_brief`` submission); this station checks it, asks the user
what only the user can answer, applies simple answers itself and lets the line pass only for a
brief that is valid, consistent, ready (``DesignBrief.ready``) and approved.

Every attempt is stateless. The state is derived from three things: the latest submission,
``ctx.answers`` (accumulated, keyed by question id) and the inputs. Question ids are stable:

* ``brief.confirm.<path>``  one critical value, e.g. ``brief.confirm.holes.h1.diameter``
* ``brief.approve.<hash>``  "is this summary right?", the hash is of the brief content, so an
  approval of an older brief never counts for a changed one
* any other id is an ``open_questions`` entry of the brief, used as the AI wrote it

Reading answers (see ``_apply_answers``):

* "Evet" / "Evet, 4,5 mm": confirm; the number in the reply is the value the user saw.
* "4,8 mm" / "4.8": the user's own value; it overrides an unconfirmed submission value.
* A confirmed value must not be changed by a later submission: the gate fails, unless the user
  has meanwhile given feedback (an open-question reply or a correction), which is the only way
  a legitimate change can come about.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

import cadai_core.stations._text as T
from cadai_core.brief import BRIEF_SCHEMA_VERSION, DesignBrief, Dim, Hole, Source, mouth_dims
from cadai_core.contracts import (
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    Question,
    StationId,
    StationOutcome,
    WorkKind,
    WorkRequest,
)
from cadai_core.line.api import Station, StationContext
from cadai_core.stations._feature_words import missing_features
from cadai_core.stations._user_claims import numbers_in, said
from cadai_core.stations.intake import category_of, route_input_problem
from cadai_core.verify.messages import num, vec

WORK_ID = "design_brief"
MAX_QUESTIONS = 5
MAX_SCHEMA_CHECKS = 8
CONFIRM_PREFIX = "brief.confirm."
APPROVE_PREFIX = "brief.approve."
EPS = 0.01  # mm slack on "is inside the box" (an entry face lies exactly on the boundary)
MARGIN = 0.5  # mm: a probe point closer than this to a surface is unreliable
ROUND_TOL = 5.5e-4  # a value shown with three decimals and typed back

L, M = T.ANALYSIS_LABEL, T.ANALYSIS_MSG

# --------------------------------------------------------------------------- reading replies

_TR = str.maketrans("İIıÇçĞğÖöŞşÜü", "iiiccggoossuu")
_YES = {"evet", "dogru", "tamam", "onay", "onayla", "onayliyorum", "onayladim"}
_YES_RE = re.compile(r"^(?P<word>[a-z]+)(?:(?:[\s,;:.!–]|-(?=\s))+(?P<rest>.*))?$", re.DOTALL)
_NUM_RE = re.compile(r"^(?P<sign>[+\-−])?\s*(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>[a-z°.]*)$")
_MM_UNITS = {"": 1.0, "mm": 1.0, "mm.": 1.0, "milimetre": 1.0, "cm": 10.0, "santim": 10.0}
_DEG_UNITS = {"": 1.0, "°": 1.0, "deg": 1.0, "derece": 1.0}
_COUNT_UNITS = {"": 1.0, "adet": 1.0, "tane": 1.0}
Unit = Literal["mm", "deg", "count"]


def _norm(text: str) -> str:
    return text.translate(_TR).lower().strip()


def parse_number(text: str, unit: Unit, positive: bool = True) -> float | None:
    """A number with the Turkish decimal comma and an optional unit ("4,8 mm", "0.5cm").

    ``positive`` (sizes, diameters, thicknesses) rejects zero and negative lengths; a position
    or offset parameter passes ``False``. A count must be a whole number >= 0."""
    m = _NUM_RE.match(_norm(text).rstrip("."))
    if m is None:
        return None
    units = {"mm": _MM_UNITS, "deg": _DEG_UNITS, "count": _COUNT_UNITS}[unit]
    factor = units.get(m["unit"])
    if factor is None:
        return None
    value = float(m["num"].replace(",", ".")) * factor
    if m["sign"] in ("-", "−"):
        value = -value
    if not math.isfinite(value):
        return None
    if unit == "mm" and positive and value <= 0:
        return None
    if unit == "count" and (value < 0 or not value.is_integer()):
        return None
    return value


@dataclass(frozen=True)
class Reply:
    """A reading of a user's answer to a confirmation question."""

    #: None for a bare "Evet" (confirms whatever value the brief has).
    value: float | None
    #: "confirm": the user said yes (possibly repeating the value); "number": gave a value.
    kind: Literal["confirm", "number"]


def parse_reply(text: str, unit: Unit, positive: bool = True) -> Reply | None:
    """None means "not understood": the question is asked again."""
    norm = _norm(text)
    m = _YES_RE.match(norm)
    if m is not None and m["word"] in _YES:
        rest = (m["rest"] or "").strip()
        if not rest:
            return Reply(None, "confirm")
        value = parse_number(rest, unit, positive)
        return None if value is None else Reply(value, "confirm")
    value = parse_number(norm, unit, positive)
    return None if value is None else Reply(value, "number")


def is_approval(text: str) -> bool:
    m = _YES_RE.match(_norm(text))
    return m is not None and m["word"] in _YES and not (m["rest"] or "").strip()


# --------------------------------------------------------------------------- brief plumbing


@dataclass(frozen=True)
class _Ref:
    """One dimension of the brief that a question can be about."""

    path: str  # the same strings as DesignBrief.unconfirmed()
    label: str
    dim: Dim
    put: Callable[[DesignBrief, Dim], DesignBrief]
    #: Must be > 0 (size, diameter, thickness, depth). Parameters may be offsets and go negative.
    positive: bool = True


def _swap[T_](items: Sequence[T_], i: int, new: T_) -> tuple[T_, ...]:
    return tuple(new if j == i else x for j, x in enumerate(items))


def _refs(brief: DesignBrief) -> list[_Ref]:
    """All askable dimensions, geometry-defining ones first."""
    refs: list[_Ref] = []
    ex = brief.expectations

    for i, d in enumerate(ex.size):

        def put_size(b: DesignBrief, nd: Dim, i: int = i) -> DesignBrief:
            size = _swap(b.expectations.size, i, nd)
            return b.model_copy(
                update={"expectations": b.expectations.model_copy(update={"size": size})}
            )

        refs.append(_Ref(f"size.{'xyz'[i]}", T.size_label(i), d, put_size))

    for i, p in enumerate(brief.parameters):

        def put_param(b: DesignBrief, nd: Dim, i: int = i) -> DesignBrief:
            new = b.parameters[i].model_copy(update={"dim": nd})
            return b.model_copy(update={"parameters": _swap(b.parameters, i, new)})

        refs.append(_Ref(f"parameters.{p.name}", p.label, p.dim, put_param, positive=False))

    def put_hole(field_name: str, i: int) -> Callable[[DesignBrief, Dim], DesignBrief]:
        def put(b: DesignBrief, nd: Dim) -> DesignBrief:
            holes = b.expectations.holes
            new = holes[i].model_copy(update={field_name: nd})
            return b.model_copy(
                update={
                    "expectations": b.expectations.model_copy(
                        update={"holes": _swap(holes, i, new)}
                    )
                }
            )

        return put

    for i, h in enumerate(ex.holes):
        refs.append(
            _Ref(
                f"holes.{h.id}.diameter",
                T.hole_diameter_label(h.id),
                h.diameter,
                put_hole("diameter", i),
            )
        )
        if h.depth is not None:
            refs.append(
                _Ref(f"holes.{h.id}.depth", T.hole_depth_label(h.id), h.depth, put_hole("depth", i))
            )

        for k, md in mouth_dims(h.mouth):
            refs.append(
                _Ref(
                    f"holes.{h.id}.mouth.{k}",
                    T.mouth_label(h.id, k),
                    md,
                    _put_mouth("holes", i, k),
                )
            )

    for i, sl in enumerate(ex.slots):
        refs.append(
            _Ref(
                f"slots.{sl.id}.width",
                T.slot_label(sl.id, "width"),
                sl.width,
                _put_slot(i, "width"),
            )
        )
        if sl.length is not None:
            refs.append(
                _Ref(
                    f"slots.{sl.id}.length",
                    T.slot_label(sl.id, "length"),
                    sl.length,
                    _put_slot(i, "length"),
                )
            )
        if sl.depth is not None:
            refs.append(
                _Ref(
                    f"slots.{sl.id}.depth",
                    T.slot_label(sl.id, "depth"),
                    sl.depth,
                    _put_slot(i, "depth"),
                )
            )
        for k, md in mouth_dims(sl.mouth):
            refs.append(
                _Ref(
                    f"slots.{sl.id}.mouth.{k}",
                    T.mouth_label(sl.id, k),
                    md,
                    _put_mouth("slots", i, k),
                )
            )

    for i, w in enumerate(ex.walls):

        def put_wall(b: DesignBrief, nd: Dim, i: int = i) -> DesignBrief:
            walls = b.expectations.walls
            new = walls[i].model_copy(update={"thickness": nd})
            return b.model_copy(
                update={
                    "expectations": b.expectations.model_copy(
                        update={"walls": _swap(walls, i, new)}
                    )
                }
            )

        refs.append(_Ref(f"walls.{w.id}.thickness", T.wall_label(w.id), w.thickness, put_wall))
    return refs


def _put_slot(i: int, field_name: str) -> Callable[[DesignBrief, Dim], DesignBrief]:
    def put(b: DesignBrief, nd: Dim) -> DesignBrief:
        slots = b.expectations.slots
        new = slots[i].model_copy(update={field_name: nd})
        ex = b.expectations.model_copy(update={"slots": _swap(slots, i, new)})
        return b.model_copy(update={"expectations": ex})

    return put


def _put_mouth(group: str, i: int, key: str) -> Callable[[DesignBrief, Dim], DesignBrief]:
    """Replace the diameter or depth of the mouth of holes[i] / slots[i]."""

    def put(b: DesignBrief, nd: Dim) -> DesignBrief:
        items = getattr(b.expectations, group)
        mouth = items[i].mouth.model_copy(update={key: nd})
        new = items[i].model_copy(update={"mouth": mouth})
        ex = b.expectations.model_copy(update={group: _swap(items, i, new)})
        return b.model_copy(update={"expectations": ex})

    return put


def brief_digest(brief: DesignBrief) -> str:
    """Stable fingerprint of the brief's content (12 hex characters)."""
    blob = json.dumps(brief.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def confirm_id(path: str) -> str:
    return CONFIRM_PREFIX + path


def approve_id(brief: DesignBrief) -> str:
    return APPROVE_PREFIX + brief_digest(brief)


def load_brief(ctx: StationContext) -> DesignBrief:
    """The approved brief ANALYSIS handed down the line (for BUILD, verification, ...)."""
    found = ctx.artifacts(kind=ArtifactKind.DESIGN_BRIEF, station=StationId.ANALYSIS)
    if not found:
        raise LookupError("no design brief artifact: the analysis station has not passed")
    return DesignBrief.model_validate_json(ctx.artifact_path(found[-1]).read_bytes())


# --------------------------------------------------------------------------- answers


@dataclass
class Applied:
    brief: DesignBrief
    #: (path, label, final dim) of every value that carries a user's word.
    kept: list[tuple[str, str, Dim]] = field(default_factory=list)
    #: (label, answered text, submitted text): the submission changed a confirmed value.
    violations: list[tuple[str, str, str]] = field(default_factory=list)
    #: path -> the reply that was not understood.
    misunderstood: dict[str, str] = field(default_factory=dict)
    #: values the user replaced with a different number (not a plain "Evet").
    changes: list[T.Change] = field(default_factory=list)


def has_feedback(answers: Mapping[str, str]) -> bool:
    """True if the user said something that may legitimately change confirmed values: a reply
    to an open question or a correction of the summary."""
    for key, text in answers.items():
        if not text.strip() or key.startswith(CONFIRM_PREFIX):
            continue
        if key.startswith(APPROVE_PREFIX) and is_approval(text):
            continue
        return True
    return False


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= ROUND_TOL + 1e-9 * max(1.0, abs(b))


def _user_dim(old: Dim, value: float) -> Dim:
    return old.model_copy(update={"value": value, "source": Source.USER, "confirmed": True})


def apply_answers(brief: DesignBrief, answers: Mapping[str, str]) -> Applied:
    """Put the user's confirmations and numbers on top of the submitted brief."""
    out = Applied(brief)
    feedback = has_feedback(answers)
    for ref in _refs(brief):
        text = answers.get(confirm_id(ref.path), "").strip()
        if not text:
            continue
        d = ref.dim
        reply = parse_reply(text, d.unit, ref.positive)
        if reply is None:
            if d.needs_confirmation:
                out.misunderstood[ref.path] = text
            continue
        if reply.value is None or _close(reply.value, d.value):
            if d.needs_confirmation:
                new = d.model_copy(update={"source": Source.USER, "confirmed": True})
                out.brief = ref.put(out.brief, new)
                out.kept.append((ref.path, ref.label, new))
            elif d.confirmed:
                out.kept.append((ref.path, ref.label, d))
            continue
        # The reply names a value that differs from the submission.
        if reply.kind == "number" and not d.confirmed:
            new = _user_dim(d, reply.value)
            out.brief = ref.put(out.brief, new)
            out.kept.append((ref.path, ref.label, new))
            out.changes.append(T.Change(ref.path, ref.label, d.value, reply.value, d.unit))
        elif feedback:
            # The user spoke after answering: the AI may have acted on it. A claim of a new
            # user value stands; an unconfirmed estimate is simply asked again.
            if d.confirmed:
                out.kept.append((ref.path, ref.label, d))
        else:
            out.violations.append(
                (
                    ref.label,
                    f"{T.short(reply.value)}{T.unit_text(d.unit)}",
                    T.dim_text(d),
                )
            )
    return out


# --------------------------------------------------------------------------- user claims

#: How much of one text input is read for the user's numbers (a recipe is a few thousand).
TEXT_READ_CHARS = 40_000


def input_texts(ctx: StationContext) -> list[str]:
    """What the user wrote: the text inputs and plain-text files (best effort, bounded)."""
    out: list[str] = []
    for art in ctx.inputs():
        if category_of(art) not in ("text", "document"):
            continue
        if art.kind is not ArtifactKind.INPUT_TEXT and not art.path.lower().endswith(
            (".txt", ".md")
        ):
            continue
        try:
            out.append(ctx.artifact_path(art).read_text("utf-8")[:TEXT_READ_CHARS])
        except (OSError, ValueError):
            continue
    return out


def _claim_key(d: Dim) -> tuple[str, float]:
    return d.unit, round(abs(d.value), 6)


def demote_unverified_claims(
    brief: DesignBrief, user_texts: Sequence[str], answers: Mapping[str, str]
) -> tuple[DesignBrief, frozenset[str]]:
    """Treat a critical ``source: "user"`` value whose number the user never wrote as an
    estimate: it is asked like one. Returns the brief and the paths that were demoted.

    The user's words are their text inputs and every reply they gave. One question per VALUE:
    look-alike uses of the same number (a hole diameter and the parameter it comes from) are
    covered by the one question, and a value the user already answered is never asked again.
    """
    numbers = numbers_in([*user_texts, *answers.values()])
    refs = _refs(brief)
    done = {_claim_key(r.dim) for r in refs if answers.get(confirm_id(r.path), "").strip()}
    out, marked = brief, []
    for r in refs:
        d = r.dim
        if d.source is not Source.USER or not d.critical or said(d.value, numbers):
            continue
        if _claim_key(d) in done:
            continue
        done.add(_claim_key(d))
        out = r.put(out, d.model_copy(update={"source": Source.INFERRED, "confirmed": False}))
        marked.append(r.path)
    return out, frozenset(marked)


# --------------------------------------------------------------------------- consistency


def _check(
    key: str,
    status: CheckStatus,
    message: str | None = None,
    *,
    required: bool = True,
    hint: str | None = None,
) -> Check:
    return Check(
        id=f"brief.consistent.{key}",
        label=L[key],
        status=status,
        required=required,
        message=message,
        fix_hint=hint if status is not CheckStatus.PASSED else None,
        fix_station=StationId.ANALYSIS,
    )


def _bad(key: str, message: str, hint: str, *, required: bool = True) -> Check:
    return _check(key, CheckStatus.FAILED, message, required=required, hint=hint)


def _list(items: Sequence[str], limit: int = 6) -> str:
    shown = ", ".join(items[:limit])
    return shown + (f" (+{len(items) - limit})" if len(items) > limit else "")


def _floats(obj: Any) -> list[float]:
    if isinstance(obj, float):
        return [obj]
    if isinstance(obj, Mapping):
        return [f for v in obj.values() for f in _floats(v)]
    if isinstance(obj, (list, tuple)):
        return [f for v in obj for f in _floats(v)]
    return []


def _dims(brief: DesignBrief) -> list[tuple[str, Dim]]:
    return [(r.path, r.dim) for r in _refs(brief)]


def _unit(v: Sequence[float]) -> tuple[float, float, float] | None:
    n = math.sqrt(sum(c * c for c in v))
    return None if n < 1e-9 else (v[0] / n, v[1] / n, v[2] / n)


def _stray_text(kind: str, p: Sequence[float], lo: Sequence[float], hi: Sequence[float]) -> str:
    """Which point lies outside the bounding box, past which face and by how much."""
    faces = (("−X (sol)", "+X (sağ)"), ("−Y (ön)", "+Y (arka)"), ("−Z (alt)", "+Z (üst)"))
    parts = []
    for i in range(3):
        if p[i] < lo[i] - EPS:
            parts.append(
                f"{faces[i][0]} yüzünün {num(lo[i] - p[i])} mm dışında (sınır {num(lo[i])})"
            )
        elif p[i] > hi[i] + EPS:
            parts.append(
                f"{faces[i][1]} yüzünün {num(p[i] - hi[i])} mm dışında (sınır {num(hi[i])})"
            )
    return f"{kind} nokta {vec(p)}: sınır kutusunun " + ", ".join(parts)


def _inside(p: Sequence[float], lo: Sequence[float], hi: Sequence[float], slack: float) -> bool:
    return all(lo[i] - slack <= p[i] <= hi[i] + slack for i in range(3))


def _hole_fit(h: Hole, extents: Sequence[float]) -> str | None:
    axis = _unit(h.axis)
    if axis is None:
        return f"{h.id} (eksen sıfır vektör)"
    k = max(range(3), key=lambda i: abs(axis[i]))
    if abs(axis[k]) >= 0.999:
        across = min(extents[i] for i in range(3) if i != k)
        along = extents[k]
    else:  # a slanted hole: only a loose bound is meaningful
        across, along = max(extents), math.sqrt(sum(e * e for e in extents))
    if h.diameter.value >= across:
        return f"{h.id} (çap {T.dim_text(h.diameter)} ≥ en dar kesit {T.short(across)} mm)"
    if not h.through and h.depth is not None and h.depth.value > along + EPS:
        return f"{h.id} (derinlik {T.dim_text(h.depth)} > parça {T.short(along)} mm)"
    return None


def _hole_has_probe(h: Hole, voids: Sequence[Sequence[float]], extents: Sequence[float]) -> bool:
    axis = _unit(h.axis)
    if axis is None:
        return True  # already reported by hole_fit
    length = h.depth.value if (not h.through and h.depth is not None) else sum(extents)
    radius = h.diameter.value / 2
    for p in voids:
        d = [p[i] - h.position[i] for i in range(3)]
        t = sum(d[i] * axis[i] for i in range(3))
        perp = math.sqrt(max(0.0, sum(c * c for c in d) - t * t))
        if -EPS <= t <= length + EPS and perp <= radius + EPS:
            return True
    return False


def stale_hints(brief: DesignBrief, changes: Sequence[T.Change]) -> list[str]:
    """Cheap hints for the AI: places that probably still carry a changed value's OLD number.

    A position or point is suspect when one coordinate equals the old value and none equals
    the new one. A hole that declares ``position_from`` the changed parameter is named outright.
    """
    ex = brief.expectations
    spots: list[tuple[str, Sequence[float]]] = [
        (f"holes.{h.id}.position", h.position) for h in ex.holes
    ]
    spots += [(f"solid_points[{i}]", p) for i, p in enumerate(ex.solid_points)]
    spots += [(f"void_points[{i}]", p) for i, p in enumerate(ex.void_points)]
    spots += [(f"walls.{w.id}.origin", w.origin) for w in ex.walls]
    spots += [(f"sections.{s.id}.point", s.point) for s in ex.sections]
    if ex.bbox_min is not None:
        spots.append(("bbox_min", ex.bbox_min))

    def has(p: Sequence[float], v: float) -> bool:
        return any(abs(c - v) < 0.005 for c in p)

    out: list[str] = []
    for ch in changes:
        if ch.unit != "mm":
            continue
        name = ch.path.removeprefix("parameters.") if ch.path.startswith("parameters.") else None
        declared = {h.id for h in ex.holes if name is not None and name in h.position_from}
        out += [f"holes.{i}.position depends on {name}" for i in sorted(declared)]
        for where, p in spots:
            if where in {f"holes.{i}.position" for i in declared}:
                continue
            if has(p, ch.old) and not has(p, ch.new):
                out.append(f"{where} ({'; '.join(f'{c:g}' for c in p)}) uses {ch.old:g}")
    return list(dict.fromkeys(out))


def check_consistency(
    brief: DesignBrief,
    *,
    input_categories: Sequence[str] = (),
    violations: Sequence[tuple[str, str, str]] = (),
    texts: Sequence[str] = (),
) -> list[Check]:
    """Checks that fail or warn; an empty list means the brief is consistent."""
    out: list[Check] = []
    ex = brief.expectations
    hint = M["consistent_hint"]

    if violations:
        where = "; ".join(
            M["user_value_item"].format(label=a, answered=b, submitted=c) for a, b, c in violations
        )
        out.append(_bad("user_values", M["user_values"].format(where=where), M["user_values_hint"]))

    ids = [q.id for q in brief.open_questions]
    dup = sorted({i for i in ids if ids.count(i) > 1 or i.startswith("brief.")})
    if dup:
        out.append(_bad("question_ids", M["question_ids"].format(where=_list(dup)), hint))

    nonfinite = [f for f in _floats(brief.model_dump()) if not math.isfinite(f)]
    if nonfinite:
        out.append(_bad("finite", M["finite"].format(where=f"{len(nonfinite)} değer"), hint))
        return out  # comparisons below are meaningless with NaN

    dims = _dims(brief)
    pos_paths = {r.path for r in _refs(brief) if r.positive}
    non_pos = [p for p, d in dims if p in pos_paths and d.unit == "mm" and d.value <= 0]
    if non_pos:
        out.append(_bad("positive", M["positive"].format(where=_list(non_pos)), hint))
    big_tol = [p for p, d in dims if d.unit == "mm" and d.value > 0 and d.tol >= d.value]
    if big_tol:
        out.append(_bad("tolerance", M["tolerance"].format(where=_list(big_tol)), hint))

    extents = [d.value for d in ex.size]
    box_ok = all(e > 0 for e in extents)
    misfit = [m for h in ex.holes if (m := _hole_fit(h, extents)) is not None] if box_ok else []
    if misfit:
        out.append(_bad("hole_fit", M["hole_fit"].format(where=_list(misfit)), hint))

    if box_ok and ex.volume_mm3 is not None:
        box_vol = extents[0] * extents[1] * extents[2]
        if ex.volume_mm3 > box_vol * (1 + 1e-6):
            out.append(
                _bad(
                    "volume",
                    M["volume_big"].format(vol=T.short(ex.volume_mm3), box=T.short(box_vol)),
                    M["volume_hint"],
                )
            )

    solid = [tuple(p) for p in ex.solid_points]
    void = [tuple(p) for p in ex.void_points]
    clash = {tuple(round(c, 2) for c in p) for p in solid} & {
        tuple(round(c, 2) for c in p) for p in void
    }
    if clash:
        out.append(
            _bad(
                "points_overlap",
                M["points_overlap"].format(where=_list([vec(p) for p in sorted(clash)])),
                hint,
            )
        )

    if ex.bbox_min is None:
        if ex.holes or solid or void:
            out.append(
                _check(
                    "box_position",
                    CheckStatus.NOT_CHECKED,
                    M["box_unknown"],
                    required=False,
                    hint=M["box_unknown_hint"],
                )
            )
    elif box_ok:
        lo = ex.bbox_min
        hi = tuple(lo[i] + extents[i] for i in range(3))
        outside = [h.id for h in ex.holes if not _inside(h.position, lo, hi, EPS)]
        if outside:
            out.append(_bad("holes_in_box", M["holes_in_box"].format(where=_list(outside)), hint))
        stray = [
            _stray_text(kind, p, lo, hi)
            for kind, pts in (("katı", solid), ("boş", void))
            for p in pts
            if not _inside(p, lo, hi, EPS)
        ]
        if stray:
            out.append(_bad("points_in_box", M["points_in_box"].format(where=_list(stray)), hint))
        near = [
            vec(p)
            for p in (*solid, *void)
            if _inside(p, lo, hi, EPS)
            and any(min(p[i] - lo[i], hi[i] - p[i]) < MARGIN for i in range(3))
        ]
        if near:
            out.append(
                _bad(
                    "points_margin",
                    M["points_margin"].format(where=_list(near)),
                    M["points_margin_hint"],
                    required=False,
                )
            )

    if box_ok:
        blind = [h.id for h in ex.holes if not _hole_has_probe(h, void, extents)]
        if blind:
            out.append(
                _bad(
                    "hole_probe",
                    M["hole_probe"].format(where=_list(blind)),
                    M["hole_probe_hint"],
                    required=False,
                )
            )

    out += _verifiability_checks(brief, texts)
    problem = route_input_problem(brief.route, input_categories)
    if problem is not None:
        out.append(_bad("route_inputs", problem.message, hint, required=False))
    return out


def _verifiability_checks(brief: DesignBrief, texts: Sequence[str]) -> list[Check]:
    """The summary must not promise what the structured expectations never measure."""
    ex = brief.expectations
    out: list[Check] = []
    missing = missing_features(brief, texts)
    if missing:
        where = "; ".join(
            M["features_missing_item"].format(
                what=m.kind.tr_plural, missing=m.kind.tr_missing, quote=T.clip(m.quote, 100)
            )
            for m in missing
        )
        out.append(
            _bad("features_missing", M["features_missing"].format(where=where), M["features_hint"])
        )
    inside = (ex.holes, ex.slots, ex.solid_points, ex.void_points, ex.sections, ex.walls)
    if brief.route.value == "parametric" and ex.volume_mm3 is None and not any(inside):
        out.append(_bad("verifiable", M["verifiable"], M["verifiable_hint"]))
    return out


# --------------------------------------------------------------------------- the station


def _schema_errors(text: str) -> tuple[DesignBrief | None, list[str]]:
    """Parse the submission. Returns the brief, or a list of corrective messages."""
    body = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n?```", body, re.DOTALL)
    if fenced:
        body = fenced.group(1)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        return None, [M["not_json"].format(line=exc.lineno, col=exc.colno, why=exc.msg)]
    if not isinstance(data, dict):
        return None, [M["not_object"]]
    try:
        brief = DesignBrief.model_validate(data)
    except ValidationError as exc:
        return None, [
            f"{T.loc_path(e['loc'])}: {T.schema_fix(e)}"
            for e in exc.errors(include_url=False, include_input=False, include_context=True)
        ]
    if brief.schema_version != BRIEF_SCHEMA_VERSION:
        return None, [
            "schema_version: "
            + M["schema_version"].format(got=brief.schema_version, want=BRIEF_SCHEMA_VERSION)
        ]
    return brief, []


class AnalysisStation(Station):
    id = StationId.ANALYSIS

    def __init__(self, require_approval: bool = True) -> None:
        self.require_approval = require_approval

    # ---- helpers

    @staticmethod
    def _work(text: str) -> StationOutcome:
        return StationOutcome(
            work=(WorkRequest(id=WORK_ID, kind=WorkKind.DESIGN_BRIEF, instructions=text),)
        )

    @staticmethod
    def _read(ctx: StationContext, sub: Artifact) -> tuple[DesignBrief | None, list[str]]:
        try:
            text = ctx.artifact_path(sub).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            return None, [M["no_utf8"]]
        return _schema_errors(text)

    @staticmethod
    def _schema_gate(errors: list[str]) -> StationOutcome:
        shown, rest = errors[:MAX_SCHEMA_CHECKS], len(errors) - MAX_SCHEMA_CHECKS
        checks = tuple(
            Check(
                id=f"brief.schema.{n}",
                label=L["schema"],
                status=CheckStatus.FAILED,
                message=msg,
                fix_hint=M["schema_hint"],
                fix_station=StationId.ANALYSIS,
                waivable=False,
            )
            for n, msg in enumerate(shown, 1)
        )
        summary = M["schema_summary"].format(n=len(errors))
        if rest > 0:
            summary = summary.rstrip(".") + M["more_errors"].format(n=rest) + "."
        return StationOutcome(gate=GateResult(checks=checks, summary=summary))

    def _questions(
        self,
        brief: DesignBrief,
        applied: Applied,
        answers: Mapping[str, str],
        unverified: frozenset[str] = frozenset(),
    ) -> list[Question]:
        qs: list[Question] = [q for q in brief.open_questions if not answers.get(q.id, "").strip()]
        needing = set(brief.unconfirmed())
        for ref in _refs(applied.brief):
            if ref.path not in needing:
                continue
            d = ref.dim
            qs.append(
                Question(
                    id=confirm_id(ref.path),
                    text=T.confirm_text(
                        ref.label,
                        d,
                        misunderstood=applied.misunderstood.get(ref.path),
                        not_in_text=ref.path in unverified,
                    ),
                    options=(T.confirm_option(d),),
                    unit=d.unit,
                )
            )
        return qs[:MAX_QUESTIONS]

    def _pass(
        self, ctx: StationContext, brief: DesignBrief, warnings: list[Check]
    ) -> StationOutcome:
        json_path = ctx.attempt_dir / "brief.json"
        json_path.write_text(brief.model_dump_json(indent=2), encoding="utf-8")
        md_path = ctx.attempt_dir / "brief.md"
        md_path.write_text(T.brief_text(brief, markdown=True), encoding="utf-8")
        artifacts = (
            ctx.add_artifact(json_path, ArtifactKind.DESIGN_BRIEF),
            ctx.add_artifact(md_path, ArtifactKind.REPORT, {"report": "brief"}),
        )
        approved = Check(
            id="brief.approved",
            label=L["approved"],
            status=CheckStatus.PASSED,
            message=M["approved_ok"] if self.require_approval else M["approved_skipped"],
        )
        checks = (
            Check(id="brief.valid", label=L["valid"], status=CheckStatus.PASSED),
            Check(
                id="brief.consistent",
                label=L["consistent"],
                status=CheckStatus.PASSED,
                message=M["consistent_ok"],
            ),
            *warnings,
            Check(
                id="brief.ready",
                label=L["ready"],
                status=CheckStatus.PASSED,
                message=M["ready_ok"],
            ),
            approved,
        )
        return StationOutcome(
            gate=GateResult(checks=checks, summary=M["pass"]), artifacts=artifacts
        )

    @staticmethod
    def _requested_paths(ctx: StationContext) -> frozenset[str]:
        """Paths of the value-change update the AI was last asked for AND has answered since.

        The station is stateless; the evidence is the latest earlier work request (its text
        names the paths) and whether the current submission was made after it.
        """
        run, sub = getattr(ctx, "run", None), ctx.submission(WORK_ID)
        if run is None or sub is None:
            return frozenset()
        for rec in reversed(run.station(StationId.ANALYSIS).attempts):
            work = [w for w in rec.work if w.id == WORK_ID]
            if rec.attempt >= ctx.attempt or not work:
                continue
            asked = T.changed_paths(work[0].instructions)
            return asked if asked and sub.attempt >= rec.attempt else frozenset()
        return frozenset()

    def _unapplied_changes(self, ctx: StationContext, applied: Applied) -> list[T.Change]:
        """The user's changes that still need the AI's update.

        A change the AI was already asked to apply, whose submission still differs from the
        user's value, is a violation: the gate fails (``applied.violations``).
        """
        if not applied.changes:
            return []
        asked = self._requested_paths(ctx)
        fresh = []
        for ch in applied.changes:
            if ch.path in asked:
                shown = f"{T.short(ch.new)}{T.unit_text(ch.unit)}"
                submitted = f"{T.short(ch.old)}{T.unit_text(ch.unit)}"
                applied.violations.append((ch.label, shown, submitted))
            else:
                fresh.append(ch)
        return fresh

    # ---- the state machine

    def run(self, ctx: StationContext) -> StationOutcome:
        sub = ctx.submission(WORK_ID)
        if sub is None:
            ids = [a.id for a in ctx.inputs()]
            return self._work(T.initial_instructions(ids, [category_of(a) for a in ctx.inputs()]))

        submitted, errors = self._read(ctx, sub)
        if submitted is None:
            return self._schema_gate(errors)

        answers = {k: v for k, v in ctx.answers.items() if v.strip()}
        texts = input_texts(ctx)
        submitted, unverified = demote_unverified_claims(submitted, texts, answers)
        applied = apply_answers(submitted, answers)
        brief = applied.brief
        changes = self._unapplied_changes(ctx, applied)

        categories = [category_of(a) for a in ctx.inputs()]
        found = check_consistency(
            brief, input_categories=categories, violations=applied.violations, texts=texts
        )
        blocking = [c for c in found if c.required]
        if blocking:
            checks = (
                Check(id="brief.valid", label=L["valid"], status=CheckStatus.PASSED),
                *found,
            )
            summary = M["consistent_fail"].format(n=len(blocking))
            return StationOutcome(gate=GateResult(checks=checks, summary=summary))

        questions = self._questions(brief, applied, answers, unverified)
        if questions:
            return StationOutcome(questions=tuple(questions))

        replies = [
            f"Q: {T.clip(q.text, 80)} A: {answers[q.id]}"
            for q in brief.open_questions
            if answers.get(q.id)
        ]
        kept = [f"{p}={d.value:g}" for p, _, d in applied.kept]
        if changes:  # the user's value differs from the submission: positions etc. are stale
            return self._work(
                T.change_instructions(changes, stale_hints(brief, changes), replies, kept)
            )
        if replies:
            return self._work(T.revision_instructions(replies, kept))
        if self.require_approval:
            qid = approve_id(brief)
            said = answers.get(qid, "")
            if not said:
                options = (T.APPROVE_OPTION,)
                # the card may group or leave out lines; the full text is an artifact the user
                # (app: "Girdi ve özet") and the AI (line view) can open while it decides
                md_path = ctx.attempt_dir / "brief.md"
                md_path.write_text(T.brief_text(brief, markdown=True), encoding="utf-8")
                return StationOutcome(
                    questions=(Question(id=qid, text=T.approval_text(brief), options=options),),
                    artifacts=(
                        ctx.add_artifact(md_path, ArtifactKind.REPORT, {"report": "brief"}),
                    ),
                )
            if not is_approval(said):
                correction = f"Correction of the summary: {said}"
                return self._work(T.revision_instructions([correction], kept))
        return self._pass(ctx, brief, found)
