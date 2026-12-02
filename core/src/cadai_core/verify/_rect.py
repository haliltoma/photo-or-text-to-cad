"""Numeric checks of rectangular slots (``Slot.shape == "rect"``): vent windows and pockets.

Measured on the ``rect_slot`` B-rep features (a closed ring of plane faces, see
``backends/_w_prism``). Whatever the B-rep does not show reliably (the ends of a cut in an
inclined or curved wall) is ``not_checked`` and not required; nothing is passed on a guess.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

import cadai_core.verify._mesh as _mesh  # noqa: PLR0402  (the module, not the package __init__: no import cycle)
import cadai_core.verify.messages as M
from cadai_core.backends.api import Feature
from cadai_core.brief import Slot

from .numeric import (
    AXIS_TOL_DEG,
    EPS,
    _angle_deg,
    _bad,
    _depth_check,
    _HoleFit,
    _lateral_axial,
    _lst,
    _nc,
    _ok,
    _through_check,
)

RECT_KINDS = ("rect_slot", "rect_slot_alt")


def rect_features(features: Sequence[Feature]) -> list[Feature]:
    return [f for f in features if f.kind in RECT_KINDS and f.axis and f.radius_mm]


def match_rect(slots: Sequence[Slot], feats: Sequence[Feature]) -> dict[int, int]:
    """Greedy one-to-one assignment brief rect slot -> B-rep rect cut, by distance of the
    slot centre from the cut's entry (or its mid-point) and then by size."""
    pairs = []
    for i, s in enumerate(slots):
        c = np.array(s.centre_point)
        a = _mesh.unit(s.axis)
        for j, f in enumerate(feats):
            if _angle_deg(a, f.axis) > 15.0:
                continue
            lat, _, fa = _lateral_axial(c, f)
            if f.entry is not None:
                over = abs(float((c - np.array(f.entry)) @ fa))
            else:
                over = max(0.0, abs(float((c - np.array(f.origin)) @ fa)) - (f.depth_mm or 0.0) / 2)
            dist = math.hypot(lat, over)
            if dist <= max(8.0, s.overall_length):
                size = abs(2 * (f.radius_mm or 0) - s.width.value) + abs(
                    (f.length_mm or 0) - s.overall_length
                )
                pairs.append((round(dist, 3), round(size, 3), i, j))
    pairs.sort()
    got: dict[int, int] = {}
    used: set[int] = set()
    for _, _, i, j in pairs:
        if i not in got and j not in used:
            got[i] = j
            used.add(j)
    return got


def _keys(s: Slot) -> list[str]:
    keys = ["width", "length", "position", "direction"]
    if (not s.through) or s.depth is not None:
        keys.append("depth")
    if s.corner_radius is not None:
        keys.append("corner_radius")
    return keys


def rect_checks(s: Slot, f: Feature | None, brep: bool, rects: Sequence[Feature], oblongs):
    sid = s.id
    keys = _keys(s)
    ids = {k: f"slot.{sid}.{k}" for k in keys}
    labs = {k: M.label(f"rslot.{k}", id=sid) for k in keys}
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
        "corner_radius": {
            "expected": s.corner_radius.value if s.corner_radius else None,
            "tolerance": s.corner_radius.tol if s.corner_radius else None,
            "unit": "mm",
        },
    }
    if not brep:
        return [
            _nc(
                ids[k],
                labs[k],
                M.text("rslot_unmeasured", id=sid),
                M.text("hole_unmeasured_hint"),
                **base[k],
            )
            for k in keys
        ]
    if f is None:
        return _missing(s, keys, ids, labs, base, centre, rects, oblongs)
    out = []
    width = 2 * (f.radius_mm or 0.0)
    length = f.length_mm or 0.0
    if abs(width - s.width.value) <= s.width.tol + EPS:
        out.append(_ok(ids["width"], labs["width"], **base["width"], actual=round(width, 6)))
    else:
        out.append(
            _bad(
                ids["width"],
                labs["width"],
                M.text(
                    "rslot_width_bad",
                    id=sid,
                    exp=M.num(s.width.value),
                    act=M.num(width),
                    tol=M.num(s.width.tol),
                ),
                M.text("rslot_width_hint", id=sid, target=M.mm(s.width.value)),
                **base["width"],
                actual=round(width, 6),
            )
        )
    ltol = base["length"]["tolerance"]
    if abs(length - s.overall_length) <= ltol + EPS:
        out.append(_ok(ids["length"], labs["length"], **base["length"], actual=round(length, 6)))
    else:
        out.append(
            _bad(
                ids["length"],
                labs["length"],
                M.text(
                    "rslot_length_bad",
                    id=sid,
                    exp=M.num(s.overall_length),
                    act=M.num(length),
                    tol=M.num(ltol),
                ),
                M.text("rslot_length_hint", id=sid, target=M.mm(s.overall_length)),
                **base["length"],
                actual=round(length, 6),
            )
        )
    out.append(_position(s, f, ids["position"], labs["position"], base["position"], centre))
    out.append(_direction(s, f, ids["direction"], labs["direction"], base["direction"], ldir))
    entry_known = f.entry is not None and f.inward is not None
    entry = np.array(f.entry) if f.entry is not None else np.array(f.origin)
    fit = _HoleFit(
        width,
        entry,
        _mesh.unit(f.inward if f.inward is not None else f.axis),
        None if f.through else f.hole_depth_mm,
        "brep",
        f,
    )
    if "depth" in keys:
        if not entry_known or (f.through is None and f.hole_depth_mm is None):
            out.append(
                _nc(
                    ids["depth"],
                    labs["depth"],
                    M.text("rslot_depth_unmeasured", id=sid),
                    M.text("hole_unmeasured_hint"),
                    required=False,
                    **base["depth"],
                    actual=None,
                )
            )
        else:
            hole_like = type("H", (), {"id": sid, "depth": s.depth})()
            out.append(
                _depth_check(hole_like, fit, ids["depth"], labs["depth"], base["depth"])  # type: ignore[arg-type]
            )
    if s.through:
        out.append(
            _through_check(sid, f"slot.{sid}.through", M.label("rslot.through", id=sid), fit)
        )
    if s.corner_radius is not None:
        out.append(
            _corner(s, f, ids["corner_radius"], labs["corner_radius"], base["corner_radius"])
        )
    if s.mouth is not None:
        out.append(
            _nc(
                f"slot.{sid}.mouth",
                M.label("rslot.mouth", id=sid),
                M.text("mouth_unmeasured", id=sid),
                M.text("hole_unmeasured_hint"),
                required=False,
                expected=s.mouth.kind,
                unit=None,
                actual=None,
            )
        )
    return out


def _position(s: Slot, f: Feature, cid, lab, base, centre):
    sid = s.id
    if f.entry is not None:
        entry = np.array(f.entry)
        d = entry - centre
        if float(np.linalg.norm(d)) <= s.position_tol + EPS:
            return _ok(cid, lab, **base, actual=_lst(entry))
        return _bad(
            cid,
            lab,
            M.text(
                "rslot_position_bad",
                id=sid,
                exp=M.vec(centre),
                act=M.vec(entry),
                dir=M.direction(d),
                tol=M.num(s.position_tol),
            ),
            M.text("rslot_position_hint", id=sid, shift=M.shift_hint(d), exp=M.vec(centre)),
            **base,
            actual=_lst(entry),
        )
    # no entry face: only the place across the axis is known
    fa = _mesh.unit(f.axis)
    d = np.array(f.origin) - centre
    d = d - float(d @ fa) * fa
    lat = float(np.linalg.norm(d))
    if lat <= s.position_tol + EPS:
        return _nc(
            cid,
            lab,
            M.text("rslot_position_entry_unmeasured", id=sid, lat=M.num(lat)),
            M.text("hole_unmeasured_hint"),
            required=False,
            **base,
            actual=_lst(f.origin),
        )
    return _bad(
        cid,
        lab,
        M.text(
            "rslot_position_bad",
            id=sid,
            exp=M.vec(centre),
            act=M.vec(np.array(f.origin) - float((np.array(f.origin) - centre) @ fa) * fa),
            dir=M.direction(d),
            tol=M.num(s.position_tol),
        ),
        M.text("rslot_position_hint", id=sid, shift=M.shift_hint(d), exp=M.vec(centre)),
        **base,
        actual=_lst(f.origin),
    )


def _direction(s: Slot, f: Feature, cid, lab, base, ldir):
    fdir = _mesh.unit(f.direction or (1.0, 0.0, 0.0))
    square = abs((f.length_mm or 0.0) - 2 * (f.radius_mm or 0.0)) <= 1e-3
    ang = _angle_deg(fdir, ldir)
    if square or ang <= AXIS_TOL_DEG + EPS:
        return _ok(cid, lab, **base, actual=_lst(fdir))
    return _bad(
        cid,
        lab,
        M.text(
            "rslot_direction_bad",
            id=s.id,
            exp=M.vec(ldir),
            act=M.vec(fdir),
            dev=M.num(ang, 1),
            tol=M.num(AXIS_TOL_DEG, 1),
        ),
        M.text("rslot_direction_hint", id=s.id, exp=M.vec(ldir)),
        **base,
        actual=_lst(fdir),
    )


def _corner(s: Slot, f: Feature, cid, lab, base):
    assert s.corner_radius is not None
    act = f.corner_radius_mm or 0.0
    if abs(act - s.corner_radius.value) <= s.corner_radius.tol + EPS:
        return _ok(cid, lab, **base, actual=round(act, 6))
    return _bad(
        cid,
        lab,
        M.text(
            "rslot_corner_bad",
            id=s.id,
            exp=M.num(s.corner_radius.value),
            act=M.num(act),
            tol=M.num(s.corner_radius.tol),
        ),
        M.text("rslot_corner_hint", id=s.id, target=M.mm(s.corner_radius.value)),
        **base,
        actual=round(act, 6),
    )


def _missing(s: Slot, keys, ids, labs, base, centre, rects, oblongs):
    sid = s.id
    pool = list(rects)
    if pool:
        n = min(pool, key=lambda g: float(np.linalg.norm(np.array(g.entry or g.origin) - centre)))
        near = M.text(
            "rslot_nearest",
            pos=M.vec(n.entry or n.origin),
            w=M.num(2 * (n.radius_mm or 0)),
            length=M.num(n.length_mm or 0),
            dist=M.num(float(np.linalg.norm(np.array(n.entry or n.origin) - centre))),
        )
    elif oblongs:
        n = min(
            oblongs, key=lambda g: float(np.linalg.norm(np.array(g.entry or g.origin) - centre))
        )
        near = M.text(
            "rslot_nearest_oblong",
            pos=M.vec(n.entry or n.origin),
            w=M.num(2 * (n.radius_mm or 0)),
            length=M.num(n.length_mm or 0),
        )
    else:
        near = M.text("rslot_nearest_none")
    msg = M.text(
        "rslot_missing",
        id=sid,
        w=M.num(s.width.value),
        length=M.num(s.overall_length),
        pos=M.vec(centre),
        near=near,
    )
    hint = M.text(
        "rslot_missing_hint",
        id=sid,
        pos=M.vec(centre),
        w=M.num(s.width.value),
        length=M.num(s.overall_length),
    )
    return [_bad(ids[k], labs[k], msg, hint, actual=None, **base[k]) for k in keys]
