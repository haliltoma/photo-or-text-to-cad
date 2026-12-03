"""2.8-F3 on the visual station: view selection from the REAL geometry of the genuine briefs and
model sources of the line evaluation (``tests/fixtures/real_parts``), the checklist artifact, and
a station that never dies on its own views.

The unit tests of the first round passed with a hand-made summary of the model; the real
daemon failed because its backend hid ``render_sheet`` (the plan never probed) and because a
view name could not be parsed back. Both are covered below, with a backend that has no
``render_sheet`` and with one that fails while drawing.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest
import trimesh

from cadai_core.backends import build123d_backend as B
from cadai_core.backends.api import (
    CustomView,
    GeometryBackend,
    RenderRequest,
)
from cadai_core.brief import (
    DesignBrief,
    Dim,
    Expectations,
    Hole,
    Placement,
    PrintIntent,
    Source,
)
from cadai_core.contracts import ArtifactKind, CheckStatus, RunStatus, StationId
from cadai_core.stations import LazyGeometryBackend
from cadai_core.stations import _views as V
from cadai_core.stations.visual import (
    VisualVerifyStation,
    build_checklist,
    build_targets,
)
from cadai_core.verify import suggest_expectations
from cadai_core.verify._mesh import load_clean, ray_hits

from ._y_support import CachedBackend, Rig

S = StationId
VV = S.VISUAL_VERIFY
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "real_parts"
PARTS = ("11", "14", "20", "23", "28")


def fixture(part: str, name: str = "brief.json") -> DesignBrief:
    return DesignBrief.model_validate_json((FIXTURES / part / name).read_text("utf-8"))


def source(part: str) -> str:
    return (FIXTURES / part / "model.py").read_text("utf-8")


@pytest.fixture(scope="module")
def backend_module(tmp_path_factory) -> CachedBackend:
    return CachedBackend(B.Build123dBackend(), tmp_path_factory.mktemp("f3-cache"))


@pytest.fixture(scope="module")
def built(backend_module, tmp_path_factory):
    out = {}
    for part in PARTS:
        r = backend_module.build(source(part), tmp_path_factory.mktemp(f"real{part}"))
        assert r.ok, (part, r.error)
        out[part] = (r, Path(r.files["stl"]))
    return out


# --------------------------------------------------------------------------- the backend interface


def test_render_sheet_is_part_of_the_backend_interface() -> None:
    assert B.Build123dBackend().supports_render_sheet is True
    assert LazyGeometryBackend().supports_render_sheet is True  # the daemon's backend

    class Minimal(GeometryBackend):
        name = "minimal"
        capabilities: ClassVar[dict[str, bool]] = {}

        def build(self, *a, **k): ...
        def measure(self, model): ...
        def features(self, model): ...
        def render(self, *a, **k): ...
        def to_glb(self, *a, **k): ...

    assert Minimal().supports_render_sheet is False
    with pytest.raises(NotImplementedError):
        Minimal().render_sheet(Path("x"), None, ["iso"])


def test_the_daemons_backend_forwards_render_sheet(tmp_path) -> None:
    """The root cause of the planner never probing on the real line: the lazy wrapper the
    daemon builds had no ``render_sheet``, so the station saw a backend that could not probe."""
    r = B.Build123dBackend().build(source("23"), tmp_path / "b")
    assert r.ok, r.error
    data = LazyGeometryBackend().render_sheet(
        Path(r.files["stl"]),
        None,
        ["top", {"label": "axis", "toward": [0, 0, 1]}],
        probes=[{"id": "p", "kind": "mouth", "points": [[0, 0, 40]]}],
        report_cell=500,
    )
    assert set(data["visible"]) == {"top", "axis"} and data["ppm"]["top"] > 0


def test_custom_views_of_a_render_request(tmp_path) -> None:
    """``RenderRequest.custom_views``: along an axis, a cut and a close-up on the same sheet."""
    backend = B.Build123dBackend()
    r = backend.build(source("14"), tmp_path / "b")
    assert r.ok, r.error
    stl = Path(r.files["stl"])
    req = RenderRequest(
        views=(),
        custom_views=(
            CustomView(name="axis h1", direction=(0, 0, 1)),
            CustomView(name="cut h1", direction=(0, 1, 0), section=((0, 0, 6), (0, 1, 0))),
            CustomView(
                name="close",
                direction=(0, 1, 0),
                section=((0, 0, 6), (0, 1, 0)),
                focus=((0, 0, 6), 6),
            ),
        ),
        max_side_px=900,
    )
    out = backend.render(stl, tmp_path / "custom.png", req)
    assert out.stat().st_size > 1000
    # the same request round-trips and the old default is untouched
    assert RenderRequest.model_validate_json(req.model_dump_json()) == req
    assert RenderRequest().custom_views == ()
    data = backend.render_sheet(
        stl,
        None,
        [
            {"label": "a", "toward": [0, 1, 0], "section": [[0, 0, 6], [0, 1, 0]]},
            {
                "label": "b",
                "toward": [0, 1, 0],
                "section": [[0, 0, 6], [0, 1, 0]],
                "focus": [[0, 0, 6], 6],
            },
        ],
        report_cell=500,
        probes=[{"id": "x", "kind": "surface", "points": [[0, 0, 6]]}],
    )
    assert data["ppm"]["b"] > 2 * data["ppm"]["a"]  # the close-up magnifies


# --------------------------------------------------------------------------- targets from geometry


def test_targets_stand_where_the_model_has_its_holes_not_where_the_brief_says(built) -> None:
    r, _stl = built["23"]
    brief = fixture("23")
    wrong = tuple(
        h.model_copy(update={"position": (h.position[0] + 2.0, h.position[1], h.position[2] - 3.0)})
        for h in brief.expectations.holes
    )
    brief = brief.model_copy(
        update={"expectations": brief.expectations.model_copy(update={"holes": wrong})}
    )
    from_geometry = {t.key: t for t in build_targets(brief, None, r.features)}
    from_brief = {t.key: t for t in build_targets(brief, None, ())}
    for h in wrong:
        assert from_brief[h.id].point == pytest.approx(h.position)  # what the summary claims
        real = from_geometry[h.id].point
        assert real[2] == pytest.approx(30.0 if h.id != "h4" else 24.0, abs=1e-3)
    # h1: the entry the B-rep gives (-16, -14, 30), whatever the summary says
    assert from_geometry["h1"].point == pytest.approx((-16, -14, 30), abs=1e-3)
    assert from_geometry["h1"].inward == pytest.approx(V.unit((0.287, 0.2408, -0.9272)), abs=2e-3)


def test_a_partly_cut_bore_without_an_entry_is_placed_at_the_end_the_brief_names(built) -> None:
    r, _ = built["14"]  # the D-shaft hole is a partial cylinder: no entry in the B-rep
    t = {t.key: t for t in build_targets(fixture("14"), None, r.features)}["h1"]
    assert t.point == pytest.approx((0, 0, 0), abs=1e-3)
    assert t.inward == pytest.approx((0, 0, 1), abs=1e-6)
    assert t.depth == pytest.approx(12.0, abs=0.01)


# --------------------------------------------------------------------------- real briefs, real views


def _sees_mouth(mesh: trimesh.Trimesh, t: V.Target, toward) -> bool:
    """Geometry, not pixels: a camera on the ``toward`` side sees the opening of ``t`` when
    nothing lies between it and the mouth points."""
    d = np.array(V.unit(toward))
    if V.dot(tuple(-c for c in (t.inward or (0, 0, 0))), tuple(d)) < V.MIN_FACING_COS:
        return False
    pts = np.array(t.mouth_probe()["points"], float)
    hits = ray_hits(mesh, pts + d * 1e-3, np.tile(d, (len(pts), 1)))
    return sum(1 for h in hits if len(h) == 0) / len(pts) >= V.MIN_SEEN_FRACTION


def _plan_for(part: str, built, backend):
    r, stl = built[part]
    brief = fixture(part)
    clean = load_clean(stl)
    assert clean.usable
    targets = build_targets(brief, clean.mesh, r.features)
    plan = VisualVerifyStation(backend)._plan(stl, "sha-" + part, targets)
    assert not plan.legacy, "the plan must be made from probes, not from the fallback"
    checklist = build_checklist(brief, mesh=clean.mesh, plan=plan, features=r.features)
    return brief, clean.mesh, {t.key: t for t in targets}, plan, checklist


@pytest.mark.parametrize("part", PARTS)
def test_every_mandatory_item_of_a_real_brief_is_seen_in_the_views_chosen_for_it(
    part, built, backend_module
) -> None:
    """Item 2 of the task: with the genuine brief and source of each part, every mandatory
    feature item points at views in which an INDEPENDENT ray test sees the feature (the mouth
    in the air for a plain or axis view; the cut plane through the axis for a cut)."""
    _, mesh, targets, plan, checklist = _plan_for(part, built, backend_module)
    by_view = {v.name: v for s in plan.sheets for v in s.views}
    mandatory = [i for i in checklist if i.targets and i.required]
    assert mandatory, part
    for item in mandatory:
        for k in item.targets:
            names = [n for _, n in plan.refs[k]]
            assert names, f"{part}/{item.id}: target {k} has no view"
            seen = False
            for n in names:
                view = by_view[n]
                if view.section is not None:  # a cut: its plane contains the axis
                    inward = targets[k].inward
                    if inward is None:  # a cavity: the cut goes through its anchor point
                        seen = seen or view.section[0] == targets[k].point
                    else:
                        seen = seen or abs(V.dot(view.section[1], inward)) < 0.05
                else:
                    seen = seen or _sees_mouth(mesh, targets[k], view.toward)
            assert seen, f"{part}/{item.id}/{k}: none of {names} shows it"


def test_14_a_hole_entering_from_the_bottom_gets_a_view_from_below(built, backend_module) -> None:
    _, _, _, plan, _ = _plan_for("14", built, backend_module)
    assert "bottom" in plan.view_names() or any(n.startswith("axis") for n in plan.view_names())


def test_20_a_hole_filled_by_the_pin_gets_a_close_cut(built, backend_module) -> None:
    """The 0.3 mm gap is invisible in a whole-part view: the plan must contain a cut of the
    centre hole, framed on it."""
    _, _, targets, plan, checklist = _plan_for("20", built, backend_module)
    by_view = {v.name: v for s in plan.sheets for v in s.views}
    refs = [n for _, n in plan.refs[next(k for k in targets if k.startswith("h1"))]]
    cuts = [by_view[n] for n in refs if by_view[n].section is not None]
    assert cuts, f"no cut for the pin hole: {refs}"
    assert cuts[0].focus is not None and cuts[0].focus[1] < 20  # framed on the hole
    assert next(i for i in checklist if i.id == "hole_count").required


def test_28_every_radial_hole_including_the_one_at_120_degrees_has_a_view(
    built, backend_module
) -> None:
    _, mesh, targets, plan, _ = _plan_for("28", built, backend_module)
    for key in ("r1", "r2", "r3", "r4", "r5", "r6"):
        assert plan.refs.get(key), f"{key}: no view"
        assert key not in plan.unseeable
    third = targets[
        "r3"
    ]  # (-9, 15.6, 37): axis (0.5, -0.87, 0): seen from -X +Y, not from the front
    names = [n for _, n in plan.refs["r3"]]
    by_view = {v.name: v for s in plan.sheets for v in s.views}
    assert any(
        by_view[n].section is not None or _sees_mouth(mesh, third, by_view[n].toward) for n in names
    )


# --------------------------------------------------------------------------- the checklist artifact


def test_the_worst_case_request_with_twelve_hole_groups_loses_no_item(
    tmp_path, backend_module, store, clock
) -> None:
    """Defect 3: 12 hole groups. The request names every id, never ends in an ellipsis, fits
    1200 characters, and the checklist artifact has a section and a place for each hole."""
    lines = ["from build123d import *", "import math", "PARAMS = {'w': 120.0}"]
    lines.append("part = Box(170, 100, 30, align=(Align.CENTER, Align.CENTER, Align.MIN))")
    hole_specs = []
    for k in range(12):
        x, y = -50 + (k % 6) * 20, -20 + (k // 6) * 40
        theta, phi = math.radians(10 + k), math.radians(30 * k)
        d = (math.sin(theta) * math.cos(phi), math.sin(theta) * math.sin(phi), -math.cos(theta))
        lines.append(
            f"part -= Location(Plane(origin=({x}, {y}, 30), z_dir={d})) * Cylinder(2.0, 80)"
        )
        hole_specs.append(
            Hole(
                id=f"h{k + 1}",
                diameter=Dim(value=4, source=Source.USER),
                position=(x, y, 30),
                axis=d,
            )
        )
    lines.append("result = part")
    src = "\n".join(lines) + "\n"
    r = backend_module.build(src, tmp_path / "b12")
    assert r.ok, r.error
    stl = Path(r.files["stl"])
    ex = Expectations.model_validate(suggest_expectations(r.measurements, r.features, stl))
    ex = ex.model_copy(
        update={"holes": tuple(hole_specs), "void_points": (), "walls": (), "min_wall_mm": None}
    )
    brief = DesignBrief(
        title="on iki delikli blok",
        summary="Test.",
        route="parametric",
        placement=Placement(description="on Z=0"),
        expectations=ex,
        intent=PrintIntent(purpose="deneme"),
    )
    rig = Rig(store, clock, backend_module)
    rig.start(brief)
    run = rig.advance()
    while run.status.value == "waiting_user":
        run = rig.answer_questions()
    rig.submit_source(src)
    run = rig.advance()
    assert run.halted_at is VV and run.status is RunStatus.WAITING_AGENT, (
        run.halted_at,
        rig.latest(run.halted_at).gate,
    )
    work = rig.latest(VV).work[0]
    text = work.instructions
    assert len(text) <= 1200 and "…" not in text
    checklist = build_checklist(brief, features=r.features)
    groups = [i.id for i in checklist if i.id.startswith("holes_")]
    assert len(groups) == 12
    for item in checklist:
        assert item.id in text, item.id
    ck = next(
        a
        for a in rig.artifacts(ArtifactKind.REPORT, VV)
        if a.meta.get("role") == "visual_checklist"
    )
    body = rig.read(ck)
    assert len(body) < 6000, len(body)  # `line view` shows 6000 characters
    for g in groups:
        assert f"## {g}" in body
    for k in range(12):
        assert f"- h{k + 1}: Ø4 mm" in body  # each hole has its own line with its own place
    # which sheet and view for each: one hint per mandatory item
    assert body.count("where: s") >= 12
    # the names of the files, the sheet table and the request agree
    renders = rig.artifacts(ArtifactKind.RENDER, VV)
    for a in renders:
        assert a.meta["file"] in body and a.id in body and a.id in text
        assert a.path.endswith(a.meta["file"])
        assert a.meta["file"].startswith(f"sheet{a.meta['index']}_")


# --------------------------------------------------------------------------- a station that never dies


class _NoSheet(GeometryBackend):
    """A geometry backend that cannot probe (no ``render_sheet``): the plain four views, and
    every other view through ``RenderRequest.custom_views``."""

    name = "no-sheet"
    capabilities: ClassVar[dict[str, bool]] = {}

    def __init__(self, real: CachedBackend) -> None:
        self.real = real
        self.requests: list[RenderRequest] = []

    @property
    def sandbox(self):
        return self.real.sandbox

    @property
    def limited_acknowledged(self):
        return getattr(self.real, "limited_acknowledged", False)

    def build(self, source, out_dir, params=None, timeout_s=120.0):
        return self.real.build(source, out_dir, params, timeout_s)

    def measure(self, model):
        return self.real.measure(model)

    def features(self, model):
        return self.real.features(model)

    def render(self, model, out_png, request):
        self.requests.append(request)
        return self.real.render(model, out_png, request)

    def to_glb(self, model, out_glb):
        return self.real.to_glb(model, out_glb)


class _BrokenViews(_NoSheet):
    """Cannot draw custom views at all."""

    def render(self, model, out_png, request):
        if request.custom_views:
            raise RuntimeError("cannot draw this view")
        return super().render(model, out_png, request)


def _start(rig: Rig, part: str) -> None:
    run = rig.advance()
    while run.status.value == "waiting_user":
        run = rig.answer_questions()
    rig.submit_source(source(part))
    run = rig.advance()
    assert run.halted_at is VV and run.status is RunStatus.WAITING_AGENT, (
        run.halted_at,
        rig.latest(run.halted_at).gate,
    )


def _unseen_verdict(rig: Rig, ids: tuple[str, ...]) -> str:
    data = json.loads(rig.verdict())
    for entry in data["items"]:
        if entry["item"] in ids:
            entry["ok"] = "unseen"
    return json.dumps(data)


def _followup_answer(rig: Rig, ok) -> str:
    text = rig.latest(VV).work[0].instructions
    import re

    rid = re.search(r"render_id (rv_[0-9a-f]{10})", text).group(1)  # type: ignore[union-attr]
    ids = re.search(r'"unseen" for: ([^.]*)\.', text).group(1).split(", ")  # type: ignore[union-attr]
    return json.dumps(
        {
            "render_id": rid,
            "matches": True,
            "items": [{"item": i, "ok": ok, "note": "ek görünüm"} for i in ids],
            "issues": [],
        }
    )


@pytest.mark.parametrize("part", ["14", "28"])
def test_the_unseen_followup_works_on_a_backend_that_has_no_render_sheet(
    part, backend_module, store, clock
) -> None:
    """Defect 1a/1b: the crash was ``ValueError: 'axis h1' is not a valid View``. A backend
    without ``render_sheet`` gets the follow-up views as ``custom_views``; nothing is parsed."""
    backend = _NoSheet(backend_module)
    rig = Rig(store, clock, backend)
    rig.start(fixture(part))
    _start(rig, part)
    ids = tuple(i.id for i in build_checklist(rig.brief) if i.targets)
    rig.engine.submit(rig.rid, VV, "visual_verdict", _unseen_verdict(rig, ids))
    run = rig.advance()
    assert run.status is RunStatus.WAITING_AGENT, (run.halted_at, rig.latest(VV).error)
    assert rig.latest(VV).work[0].id == "visual_followup"
    custom = [c.name for req in backend.requests for c in req.custom_views]
    assert any(n.startswith("axis ") for n in custom) and any(n.startswith("cut ") for n in custom)
    rig.engine.submit(rig.rid, VV, "visual_followup", _followup_answer(rig, True))
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)


def test_views_that_cannot_be_drawn_make_the_item_not_checked_not_a_crash(
    backend_module, store, clock
) -> None:
    """Defect 1b: whatever goes wrong while drawing the extra views, the unseen items are
    reported (optional, not checked, with a message) and the line goes on."""
    backend = _BrokenViews(backend_module)
    rig = Rig(store, clock, backend)
    rig.start(fixture("14"))
    _start(rig, "14")
    ids = tuple(i.id for i in build_checklist(rig.brief) if i.targets)
    rig.engine.submit(rig.rid, VV, "visual_verdict", _unseen_verdict(rig, ids))
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)
    checks = rig.checks(VV)
    assert checks["visual.followup"].status is CheckStatus.NOT_CHECKED
    assert checks["visual.followup"].required is False
    for i in ids:
        assert checks[f"visual.items.{i}"].status is CheckStatus.NOT_CHECKED
        assert checks[f"visual.items.{i}"].required is False
    assert rig.latest(VV).error is None


def test_a_spent_verdict_is_not_read_again_after_retry(backend_module, store, clock) -> None:
    """Defect 1c at station level: a verdict that failed its gate is spent."""
    rig = Rig(store, clock, backend_module)
    rig.start(fixture("14"))
    _start(rig, "14")
    rig.engine.submit(rig.rid, VV, "visual_verdict", "{broken")
    run = rig.advance()
    assert rig.status(VV) == "failed" and run.halted_at is VV
    rig.engine.retry(rig.rid)
    assert rig.status(VV) == "waiting_agent"  # asked again, not failed the same way
    rig.submit_verdict()
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)
