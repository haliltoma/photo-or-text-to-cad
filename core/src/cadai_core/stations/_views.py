"""Which views the visual station shows, chosen so that every checklist item can be seen.

A checklist item asks the AI about a feature (a hole, a cavity). The old fixed set of four
views could not show a blind hole on the underside or a hole in the -X face, and the AI could
only answer "no" to a question about something it had never been shown. This module

* turns each feature into a ``Target`` with ``probes`` (3D sample points);
* asks the renderer which views see those points (the renderer answers from the very depth
  buffer it draws, see ``_w_render``: a "mouth" point is seen when nothing is in front of the
  opening, a "surface" point when the buffer shows a surface at its depth);
* picks the smallest set of views that covers every target (greedy set cover), packs them into
  contact sheets of at most four views, and records, per target, where to look;
* leaves out of the mandatory list what no view can show.

Pure functions: the station does the rendering. Everything is deterministic.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

Vec = tuple[float, float, float]

#: Camera directions of the named views; ``_w_render.VIEWS`` is the source (a test compares).
STANDARD: dict[str, Vec] = {
    "iso": (1, -1, 0.9),
    "iso_back": (-1, 1, 0.9),
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "top": (0, 0, 1),
    "bottom": (0, 0, -1),
}
BASELINE = ("iso", "front", "top", "right")
EXTRA_STANDARD = ("bottom", "back", "left", "iso_back")
VIEWS_PER_SHEET = 4
MAX_SHEETS = 3
MIN_SEEN_FRACTION = 0.6  # of a target's sample points
MIN_CUT_SEEN = 1  # sample points on the cap beside a cut hole
MIN_MOUTH_PX = 4.0  # an opening smaller than this on screen cannot be judged
MIN_FACING_COS = 0.26  # the opening must face the camera within about 75 degrees
MAX_FOLLOWUP_TARGETS = 6


# --------------------------------------------------------------------------- vectors


def unit(v: Sequence[float]) -> Vec:
    n = math.sqrt(sum(c * c for c in v))
    if n == 0:
        raise ValueError("zero vector")
    return (v[0] / n, v[1] / n, v[2] / n)


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def cross(a: Sequence[float], b: Sequence[float]) -> Vec:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _add(a: Sequence[float], b: Sequence[float], k: float = 1.0) -> Vec:
    return (a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2])


def perpendiculars(axis: Vec) -> tuple[Vec, Vec]:
    """Two unit vectors that, with ``axis``, form an orthonormal frame."""
    ref = min(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), key=lambda e: abs(dot(e, axis)))
    u = unit(cross(axis, ref))
    return u, unit(cross(axis, u))


# --------------------------------------------------------------------------- views and targets


@dataclass(frozen=True)
class ViewSpec:
    name: str  # also the label drawn on the tile
    toward: Vec  # from the model towards the camera
    up: Vec | None = None
    section: tuple[Vec, Vec] | None = None  # (point, normal): the half the normal points to goes
    standard: bool = False
    focus: tuple[Vec, float] | None = None  # (centre, half extent mm): a close-up

    def job(self) -> str | dict[str, Any]:
        """The view as ``GeometryBackend.render_sheet`` takes it."""
        if self.standard and self.section is None and self.focus is None:
            return self.name
        return {
            "label": self.name,
            "toward": list(self.toward),
            "up": list(self.up) if self.up else None,
            "section": [list(self.section[0]), list(self.section[1])] if self.section else None,
            "focus": [list(self.focus[0]), self.focus[1]] if self.focus else None,
        }


def standard_view(name: str) -> ViewSpec:
    return ViewSpec(name, unit(STANDARD[name]), standard=True)


@dataclass(frozen=True)
class Target:
    """A feature the checklist asks about."""

    key: str  # "h1", "cavity"
    items: tuple[str, ...]  # checklist item ids that depend on it
    point: Vec  # where its opening is (hole: entry centre; cavity: a point inside it)
    inward: Vec | None  # unit axis into the material; None for a cavity
    radius: float  # of the opening (mm); a cavity has none
    depth: float  # how far the bore is probed along the axis
    #: A blind feature: its depth is only readable in a section through its axis, so the
    #: checklist points there first (an opening view shows a ring of circles, nothing more).
    blind: bool = False

    @property
    def is_cavity(self) -> bool:
        return self.inward is None

    def mouth_probe(self) -> dict[str, Any]:
        if self.inward is None:
            return {"id": f"m:{self.key}", "kind": "mouth", "points": [list(self.point)]}
        u, v = perpendiculars(self.inward)
        pts = [self.point]
        for k in range(8):
            a = math.pi * k / 4
            pts.append(
                _add(
                    _add(self.point, u, 0.6 * self.radius * math.cos(a)),
                    v,
                    0.6 * self.radius * math.sin(a),
                )
            )
        return {"id": f"m:{self.key}", "kind": "mouth", "points": [list(p) for p in pts]}

    def cut_normal(self) -> Vec:
        """Normal of the plane through the axis that the cut view looks at."""
        if self.inward is None:
            return (0.0, 1.0, 0.0)
        # a world axis perpendicular to the bore when there is one, else any perpendicular
        for e in ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)):
            if abs(dot(e, self.inward)) < 0.02:
                return e
        return perpendiculars(self.inward)[0]

    def cut_probe(self) -> dict[str, Any]:
        if self.inward is None:
            return {"id": f"c:{self.key}", "kind": "mouth", "points": [list(self.point)]}
        side = unit(cross(self.cut_normal(), self.inward))
        pts = []
        for frac in (0.3, 0.6):
            centre = _add(self.point, self.inward, frac * self.depth)
            for sign in (1.0, -1.0):
                pts.append(list(_add(centre, side, sign * 1.4 * self.radius)))
        return {"id": f"c:{self.key}", "kind": "surface", "points": pts}

    def axis_view(self) -> ViewSpec | None:
        if self.inward is None:
            return None
        toward = tuple(-c for c in self.inward)
        return ViewSpec(f"axis {self.key}", toward)  # type: ignore[arg-type]

    def close_up(self) -> tuple[Vec, float] | None:
        """Region of the bore for a close-up cut: a clearance of a few tenths of a millimetre
        or a thin wall is invisible when the whole part is in the picture."""
        if self.inward is None:
            return None
        centre = _add(self.point, self.inward, 0.5 * self.depth)
        return centre, max(2.5 * self.radius, 0.6 * self.depth + self.radius, 5.0)

    def cut_views(self) -> tuple[ViewSpec, ...]:
        n = self.cut_normal()
        section = (self.point, n)
        if self.inward is None:
            iso = ViewSpec(f"cut {self.key} iso", unit((-1.0, 1.0, 0.9)), section=section)
            return (ViewSpec(f"cut {self.key}", n, section=section), iso)
        return (ViewSpec(f"cut {self.key}", n, section=section, focus=self.close_up()),)


def probes_for(targets: Sequence[Target]) -> list[dict[str, Any]]:
    out = []
    for t in targets:
        out.append(t.mouth_probe())
        out.append(t.cut_probe())
    return out


# --------------------------------------------------------------------------- visibility


Results = Mapping[str, Mapping[str, Sequence[int]]]  # view -> probe -> [seen, total]


def sees(
    target: Target,
    view: ViewSpec,
    results: Results,
    ppm: Mapping[str, float],
    *,
    cut: bool,
) -> bool:
    """Does ``view`` show ``target``? (``cut``: the view is the section made for the target.)"""
    if target.is_cavity and not cut:
        return False  # an enclosed cavity is only ever shown by a cut
    row = results.get(view.name)
    if row is None:
        return False
    pid = f"{'c' if cut else 'm'}:{target.key}"
    pair = row.get(pid)
    if pair is None or pair[1] == 0:
        return False
    seen, total = pair
    if cut and not target.is_cavity:
        enough = seen >= MIN_CUT_SEEN
    else:
        enough = seen / total >= MIN_SEEN_FRACTION
    if not enough or target.is_cavity:
        return enough
    scale = ppm.get(view.name, 0.0)
    facing = 1.0 if cut else dot(tuple(-c for c in target.inward or (0, 0, 0)), unit(view.toward))
    if not cut and facing < MIN_FACING_COS:
        return False
    return 2 * target.radius * scale * (1.0 if cut else facing) >= MIN_MOUTH_PX


# --------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class Sheet:
    name: str
    views: tuple[ViewSpec, ...]


@dataclass(frozen=True)
class Plan:
    sheets: tuple[Sheet, ...]
    #: target key -> ((sheet number from 1, view name), ...) where to look
    refs: Mapping[str, tuple[tuple[int, str], ...]]
    #: target keys no view could show
    unseeable: tuple[str, ...] = ()
    #: True when visibility was not tested (no custom-view renderer): every item stays mandatory
    legacy: bool = False

    def view_names(self) -> list[str]:
        return [v.name for s in self.sheets for v in s.views]


def _priority(view: ViewSpec, cut: bool) -> int:
    if cut:
        return 4
    if view.standard:
        return {"iso": 0, "front": 1, "top": 1, "right": 1}.get(view.name, 2)
    return 3


def plan_views(
    targets: Sequence[Target],
    candidates: Sequence[tuple[ViewSpec, bool]],
    results: Results,
    ppm: Mapping[str, float],
    cut_for: Mapping[str, str] | None = None,
) -> Plan:
    """Pick views (greedy set cover) so every target that CAN be seen is, then pack them.

    ``candidates``: ``(view, is_cut_view)`` pairs that were probed; a cut view only counts for
    the target it was made for (its name ends with the target key). ``cut_for`` maps a blind
    target's key to the key whose cut view shows its depth (itself, or the representative of
    its look-alikes): that cut view is always drawn and is the first place the item points to.
    """
    covers: dict[str, set[str]] = {t.key: set() for t in targets}
    by_name = {v.name: (v, cut) for v, cut in candidates}
    for view, cut in candidates:
        for t in targets:
            if cut and not (view.name == f"cut {t.key}" or view.name.startswith(f"cut {t.key} ")):
                continue
            if sees(t, view, results, ppm, cut=cut):
                covers[t.key].add(view.name)
    unseeable = tuple(k for k, v in covers.items() if not v)
    todo = {k for k, v in covers.items() if v}
    chosen: list[str] = []
    if "iso" in by_name:
        chosen.append("iso")
    todo -= {k for k in todo if "iso" in covers[k]}
    while todo:
        best = max(
            (n for n in by_name if n not in chosen),
            key=lambda n: (
                sum(1 for k in todo if n in covers[k]),
                -_priority(*by_name[n]),
                n,
            ),
            default=None,
        )
        if best is None or not any(best in covers[k] for k in todo):
            break
        chosen.append(best)
        todo -= {k for k in todo if best in covers[k]}
    depth_view: dict[str, str] = {}
    for key, rep in (cut_for or {}).items():
        names = sorted(n for n in covers.get(rep, ()) if by_name[n][1])
        if names:
            depth_view[key] = names[0]
            if names[0] not in chosen:
                chosen.append(names[0])
    flat = [n for n in chosen if not by_name[n][1]]
    for name in BASELINE:  # pad the first sheet with the plain views a person expects
        if len(flat) < VIEWS_PER_SHEET and name not in flat and name in by_name:
            flat.append(name)
    order = {n: i for i, n in enumerate(BASELINE)}
    flat.sort(key=lambda n: (order.get(n, len(order)), chosen.index(n) if n in chosen else 0))
    cuts = [n for n in chosen if by_name[n][1]]
    sheets: list[Sheet] = []
    for names, label in ((flat, "overview"), (cuts, "section")):
        for i in range(0, len(names), VIEWS_PER_SHEET):
            part = names[i : i + VIEWS_PER_SHEET]
            name = label if i == 0 else f"{label} {i // VIEWS_PER_SHEET + 1}"
            if len(sheets) < MAX_SHEETS:
                sheets.append(Sheet(name, tuple(by_name[n][0] for n in part)))
    placed = {v.name: (i + 1, v.name) for i, s in enumerate(sheets) for v in s.views}
    refs: dict[str, tuple[tuple[int, str], ...]] = {}
    for t in targets:
        hit = [placed[n] for n in covers[t.key] if n in placed]
        # the plain views first (they are the ones a person looks at), the sheet order otherwise
        hit.sort(key=lambda r: (r[0], r[1]))
        if t.key in depth_view and depth_view[t.key] in placed:
            first = placed[depth_view[t.key]]  # a blind depth is read in the section
            hit = [first] + [r for r in hit if r != first]
        if hit:
            refs[t.key] = tuple(hit[:2])
        elif t.key not in unseeable:
            unseeable += (t.key,)  # coverable in theory, but its sheet did not fit the page limit
    return Plan(tuple(sheets), refs, unseeable)


def legacy_plan(cavity: bool) -> Plan:
    """Without a renderer that can probe: the four plain views, plus a cut sheet for a cavity."""
    sheets = [Sheet("overview", tuple(standard_view(n) for n in BASELINE))]
    if cavity:
        section = ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0))  # the station fills the point in
        names = ("iso", "iso_back", "front", "back")
        sheets.append(
            Sheet(
                "section",
                tuple(
                    ViewSpec(n, unit(STANDARD[n]), section=section, standard=True) for n in names
                ),
            )
        )
    return Plan(tuple(sheets), {}, (), legacy=True)


def followup_sheets(targets: Sequence[Target]) -> tuple[Sheet, ...]:
    """Extra views for targets the AI could not see: down the axis, and a cut through it."""
    views: list[ViewSpec] = []
    for t in list(targets)[:MAX_FOLLOWUP_TARGETS]:
        axis = t.axis_view()
        if axis is not None:
            views.append(axis)
        views.append(t.cut_views()[0])
    sheets = []
    for i in range(0, len(views), VIEWS_PER_SHEET):
        sheets.append(
            Sheet(f"followup {i // VIEWS_PER_SHEET + 1}", tuple(views[i : i + VIEWS_PER_SHEET]))
        )
    return tuple(sheets)
