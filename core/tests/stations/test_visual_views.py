"""The view planner, the hole grouping and the "unseen" answer (task 2.8-F2, item 2)."""

from __future__ import annotations

import json
import math
import re

import pytest

from cadai_core.backends._w_render import VIEWS as WORKER_VIEWS
from cadai_core.brief import Dim, Hole, Source
from cadai_core.contracts import ArtifactKind, CheckStatus, RunStatus, StationId
from cadai_core.stations import _views as V
from cadai_core.stations._text_y import item_failed_hint
from cadai_core.stations.visual import (
    FOLLOWUP_ID,
    ChecklistItem,
    apply_plan,
    group_holes,
    parse_verdict,
)

from ._y_support import GOLDEN, Rig

S = StationId
VV = S.VISUAL_VERIFY


def hole(i: str, axis: tuple[float, float, float]) -> Hole:
    return Hole(id=i, diameter=Dim(value=4, source=Source.USER), position=(1, 2, 3), axis=axis)


def tilted(deg: float, toward=(1.0, 0.0)) -> tuple[float, float, float]:
    t = math.radians(deg)
    return (math.sin(t) * toward[0], math.sin(t) * toward[1], -math.cos(t))


# --------------------------------------------------------------------------- grouping


def test_axis_aligned_holes_share_a_group_by_direction() -> None:
    groups = group_holes((hole("a", (0, 0, -1)), hole("b", (0, 0, -1)), hole("c", (1, 0, 0))))
    assert [(g.id, g.members) for g in groups] == [
        ("holes_neg_z", ("a", "b")),
        ("holes_pos_x", ("c",)),
    ]


def test_a_slightly_off_axis_is_still_along_the_axis() -> None:
    groups = group_holes((hole("a", (0, 0, -1)), hole("b", tilted(2.0))))
    assert len(groups) == 1 and groups[0].id == "holes_neg_z" and len(groups[0].members) == 2


def test_a_really_tilted_hole_is_oblique_and_described_by_its_angle() -> None:
    # 16 degrees off -Z used to count as "along -Z" (the old test allowed about 18 degrees)
    groups = group_holes((hole("a", (0, 0, -1)), hole("b", tilted(16.0))))
    assert [g.id for g in groups] == ["holes_neg_z", "holes_oblique"]
    oblique = groups[1]
    assert "16 deg from -Z" in oblique.en and "+X" in oblique.en and "oblique" in oblique.en
    assert "16° sapmış" in oblique.tr


def test_four_oblique_holes_are_four_oblique_groups_and_none_is_along_an_axis() -> None:
    el, az = math.radians(-30), math.radians(15)
    axes = [
        tilted(22, (math.cos(math.radians(40)), math.sin(math.radians(40)))),
        tilted(28, (math.cos(math.radians(145)), math.sin(math.radians(145)))),
        tilted(16, (math.cos(math.radians(-80)), math.sin(math.radians(-80)))),
        (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)),
    ]
    groups = group_holes(tuple(hole(f"h{i}", a) for i, a in enumerate(axes, 1)))
    assert [g.id for g in groups] == [
        "holes_oblique",
        "holes_oblique_2",
        "holes_oblique_3",
        "holes_oblique_4",
    ]
    assert all(not g.id.startswith("holes_neg") for g in groups)
    assert "33 deg from +X" in groups[3].en and "+Y/-Z" in groups[3].en


def test_nearly_parallel_oblique_holes_form_one_group() -> None:
    groups = group_holes((hole("a", tilted(30.0)), hole("b", tilted(31.5))))
    assert len(groups) == 1 and groups[0].members == ("a", "b")


# --------------------------------------------------------------------------- the planner


def test_the_standard_views_mirror_the_renderer() -> None:
    assert set(V.STANDARD) == set(WORKER_VIEWS)
    for name, toward in V.STANDARD.items():
        assert V.unit(toward) == pytest.approx(V.unit(WORKER_VIEWS[name][0]))


def target(key: str, point, inward, items=("hole_count",)) -> V.Target:
    return V.Target(key, items, point, inward, 2.0, 5.0)


def results_for(seen: dict[str, set[str]]) -> dict:
    """view -> probe results where ``seen[view]`` lists the target keys that view shows."""
    views = {v for keys in seen.values() for v in [*keys]} and set(seen)
    out = {}
    for view in views:
        out[view] = {}
        for pid in {f"m:{k}" for ks in seen.values() for k in ks} | {
            f"c:{k}" for ks in seen.values() for k in ks
        }:
            out[view][pid] = [9, 9] if pid[2:] in seen[view] else [0, 9]
    return out


def candidates(*names: str):
    return [(V.standard_view(n), False) for n in names]


def test_the_smallest_view_set_covers_every_feature_and_adds_a_sheet_past_four() -> None:
    a = target("a", (0, 0, 10), (0, 0, -1))
    b = target("b", (0, 0, 0), (0, 0, 1))
    c = target("c", (-5, 0, 5), (1, 0, 0))
    seen = {
        "iso": {"a"},
        "top": {"a"},
        "bottom": {"b"},
        "left": {"c"},
        "front": set(),
        "right": set(),
    }
    plan = V.plan_views(
        [a, b, c],
        candidates(*seen),
        results_for(seen),
        {n: 20.0 for n in seen},
    )
    names = [v.name for s in plan.sheets for v in s.views]
    assert names[0] == "iso" and {"bottom", "left"} <= set(names)
    assert not plan.unseeable
    assert plan.refs["b"] == ((1, "bottom"),) and plan.refs["c"] == ((1, "left"),)
    assert all(len(s.views) <= 4 for s in plan.sheets)


def test_more_than_four_views_need_a_second_sheet() -> None:
    names = ["bottom", "back", "left", "iso_back", "front"]
    ts = [
        target(f"t{i}", (0, 0, 0), tuple(-c for c in V.unit(V.STANDARD[n])))
        for i, n in enumerate(names)
    ]
    every = ["iso", "front", "top", "right", "bottom", "back", "left", "iso_back"]
    seen = {n: set() for n in every}
    for i, n in enumerate(names):
        seen[n].add(f"t{i}")
    plan = V.plan_views(ts, candidates(*every), results_for(seen), {n: 20.0 for n in every})
    assert not plan.unseeable
    assert len(plan.sheets) == 2 and len(plan.sheets[0].views) == 4
    assert plan.sheets[1].name == "overview 2"


def test_a_feature_no_view_shows_is_left_out_and_its_item_becomes_optional() -> None:
    a = target("a", (0, 0, 10), (0, 0, -1), ("hole_count", "holes_neg_z"))
    seen = {"iso": {"a"}, "front": set(), "top": set(), "right": set()}
    b = target("b", (0, 0, 0), (0, 0, 1), ("hole_count", "holes_pos_z"))
    plan = V.plan_views([a, b], candidates(*seen), results_for(seen), {n: 20.0 for n in seen})
    assert plan.unseeable == ("b",)
    items = (
        ChecklistItem("hole_count", "n", "n", ("a", "b")),
        ChecklistItem("holes_neg_z", "x", "x", ("a",)),
        ChecklistItem("holes_pos_z", "y", "y", ("b",)),
        ChecklistItem("shape", "s", "s"),
    )
    out = {i.id: i for i in apply_plan(items, plan)}
    assert out["holes_pos_z"].required is False and out["hole_count"].required is False
    assert out["holes_neg_z"].required and out["holes_neg_z"].where == "s1:iso"
    assert out["shape"].required and out["shape"].where == ""


def test_a_tiny_or_edge_on_opening_does_not_count_as_seen() -> None:
    t = V.Target("a", ("hole_count",), (0, 0, 5), (0, 0, -1), 0.4, 3.0)
    res = {"top": {"m:a": [9, 9]}, "front": {"m:a": [9, 9]}}
    assert not V.sees(t, V.standard_view("top"), res, {"top": 4.0}, cut=False)  # 3.2 px
    assert V.sees(t, V.standard_view("top"), res, {"top": 10.0}, cut=False)
    assert not V.sees(t, V.standard_view("front"), res, {"front": 50.0}, cut=False)  # edge on


def test_probe_points_lie_around_the_opening() -> None:
    t = V.Target("a", ("hole_count",), (10, 0, 0), (0, 0, -1), 2.0, 6.0)
    pts = t.mouth_probe()["points"]
    assert len(pts) == 9 and pts[0] == (10, 0, 0) or pts[0] == [10, 0, 0]
    assert all(abs(p[2]) < 1e-9 for p in pts)
    assert max(math.hypot(p[0] - 10, p[1]) for p in pts) == pytest.approx(1.2)
    cut = t.cut_probe()
    assert cut["kind"] == "surface" and len(cut["points"]) == 4


def test_the_followup_sheet_looks_down_the_axis_and_cuts_through_it() -> None:
    t = V.Target("h", ("hole_count",), (0, 0, 10), (0, 0, -1), 2.0, 6.0)
    sheets = V.followup_sheets([t])
    names = [v.name for v in sheets[0].views]
    assert names == ["axis h", "cut h"]
    axis, cut = sheets[0].views
    assert axis.toward == (0, 0, 1)  # the camera sits on the entry side
    assert cut.section is not None and abs(V.dot(cut.section[1], (0, 0, -1))) < 1e-9


# --------------------------------------------------------------------------- the verdict


def test_the_verdict_accepts_unseen_and_still_refuses_other_strings() -> None:
    base = '{"render_id":"rv_0123456789","matches":true,"items":[{"item":"a","ok":%s}]}'
    ok, why = parse_verdict(base % '"unseen"')
    assert ok is not None and ok.items[0].ok == "unseen", why
    assert parse_verdict(base % "true")[0] is not None
    assert parse_verdict(base % '"yes"')[0] is None
    assert parse_verdict(base % '"true"')[0] is None


def test_the_fix_hint_follows_the_note() -> None:
    seen = item_failed_hint("2 delik", "I cannot see the holes in any view")
    assert "unseen" in seen and seen.index("unseen") < seen.index("kaynağı düzeltip")
    real = item_failed_hint("2 delik", "I see 3 holes, expected 4")
    assert real.index("kaynağı düzeltip") < real.index("unseen")


# --------------------------------------------------------------------------- the station


def at_visual(rig: Rig) -> None:
    rig.submit_source(GOLDEN)
    rig.advance()
    assert rig.status(VV) == "waiting_agent", rig.run.halted_at


def verdict_with(rig: Rig, **ok_by_item) -> str:
    data = json.loads(rig.verdict())
    for entry in data["items"]:
        if entry["item"] in ok_by_item:
            entry["ok"] = ok_by_item[entry["item"]]
    return json.dumps(data)


def followup_id(rig: Rig) -> str:
    text = rig.latest(VV).work[0].instructions
    return re.search(r"render_id (rv_[0-9a-f]{10})", text).group(1)  # type: ignore[union-attr]


def failed_attempts(rig: Rig) -> int:
    return sum(1 for a in rig.run.station(VV).attempts if a.gate is not None and not a.gate.passed)


def test_an_unseen_answer_is_no_failure_and_asks_again_only_about_those_items(rig: Rig) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, VV, "visual_verdict", verdict_with(rig, holes_neg_z="unseen"))
    run = rig.advance()
    assert run.status is RunStatus.WAITING_AGENT and run.halted_at is VV
    work = rig.latest(VV).work[0]
    assert work.id == FOLLOWUP_ID
    assert "holes_neg_z" in work.instructions and "shape" not in work.instructions
    assert "NOT failures" in work.instructions and len(work.instructions) <= 1200
    assert failed_attempts(rig) == 0
    sheets = [
        a for a in rig.artifacts(ArtifactKind.RENDER, VV) if a.meta["sheet"].startswith("followup")
    ]
    assert sheets and any(v.startswith(("axis", "cut")) for v in sheets[0].meta["views"])
    assert all(a.id in work.instructions for a in sheets)


def test_a_followup_answer_replaces_the_unseen_one_and_the_line_completes(rig: Rig) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, VV, "visual_verdict", verdict_with(rig, holes_neg_z="unseen"))
    rig.advance()
    answer = {
        "render_id": followup_id(rig),
        "matches": True,
        "items": [{"item": "holes_neg_z", "ok": True, "note": "two holes in the axis view"}],
        "issues": [],
    }
    rig.engine.submit(rig.rid, VV, FOLLOWUP_ID, json.dumps(answer))
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)
    assert rig.checks(VV)["visual.items.holes_neg_z"].status is CheckStatus.PASSED


def test_a_followup_failure_is_a_real_failure(rig: Rig) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, VV, "visual_verdict", verdict_with(rig, holes_neg_z="unseen"))
    rig.advance()
    answer = {
        "render_id": followup_id(rig),
        "matches": True,
        "items": [{"item": "holes_neg_z", "ok": False, "note": "only one hole in the cut"}],
        "issues": [],
    }
    rig.engine.submit(rig.rid, VV, FOLLOWUP_ID, json.dumps(answer))
    run = rig.advance()
    assert run.halted_at is VV and run.status is RunStatus.HALTED
    assert rig.checks(VV)["visual.items.holes_neg_z"].status is CheckStatus.FAILED


def test_unseen_twice_is_an_optional_not_checked_item_and_is_reported(rig: Rig) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, VV, "visual_verdict", verdict_with(rig, holes_neg_z="unseen"))
    rig.advance()
    answer = {
        "render_id": followup_id(rig),
        "matches": True,
        "items": [{"item": "holes_neg_z", "ok": "unseen", "note": "still hidden"}],
        "issues": [],
    }
    rig.engine.submit(rig.rid, VV, FOLLOWUP_ID, json.dumps(answer))
    run = rig.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, rig.latest(run.halted_at).gate)
    check = rig.checks(VV)["visual.items.holes_neg_z"]
    assert check.status is CheckStatus.NOT_CHECKED and check.required is False
    delivery = next(
        a for a in rig.artifacts(ArtifactKind.REPORT, S.DELIVER) if a.meta["role"] == "delivery"
    )
    report = json.loads(rig.read(delivery))
    warned = [w for st in report["stations"] for w in st["warnings"]]
    assert any(w["check"] == "visual.items.holes_neg_z" for w in warned)


def test_a_stale_followup_is_asked_again(rig: Rig) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, VV, "visual_verdict", verdict_with(rig, holes_neg_z="unseen"))
    rig.advance()
    answer = {
        "render_id": "rv_ffffffffff",
        "matches": True,
        "items": [{"item": "holes_neg_z", "ok": True}],
        "issues": [],
    }
    rig.engine.submit(rig.rid, VV, FOLLOWUP_ID, json.dumps(answer))
    run = rig.advance()
    assert run.status is RunStatus.WAITING_AGENT
    assert "older request rv_ffffffffff" in rig.latest(VV).work[0].instructions


def test_the_general_items_cannot_be_unseen(rig: Rig) -> None:
    at_visual(rig)
    rig.engine.submit(rig.rid, VV, "visual_verdict", verdict_with(rig, shape="unseen"))
    run = rig.advance()
    assert run.halted_at is VV and run.status is RunStatus.HALTED
    assert rig.checks(VV)["visual.items.shape"].status is CheckStatus.FAILED


def test_the_request_names_the_sheet_and_the_view_for_each_feature(rig: Rig) -> None:
    at_visual(rig)
    text = rig.latest(VV).work[0].instructions
    assert "holes_neg_z" in text and "…" not in text
    ck = next(
        a
        for a in rig.artifacts(ArtifactKind.REPORT, VV)
        if a.meta.get("role") == "visual_checklist"
    )
    assert ck.id in text
    body = rig.read(ck)
    assert re.search(r"## holes_neg_z\n.*\nwhere: s1:[a-z_]+", body), body
    assert 'ok:"unseen"' in text and "sheet 1" in text


def test_slots_of_the_brief_are_targets_and_get_their_own_item(brief) -> None:
    from cadai_core.brief import Slot
    from cadai_core.stations.visual import build_checklist, build_targets

    slot = Slot(
        id="s1",
        width=Dim(value=4, source=Source.USER),
        length=Dim(value=12, source=Source.USER),
        position=(20, 15, 3),
        direction=(1, 0, 0),
    )
    ex = brief.expectations.model_copy(update={"slots": (slot,), "void_points": (), "walls": ()})
    with_slot = brief.model_copy(update={"expectations": ex})
    targets = {t.key: t for t in build_targets(with_slot)}
    assert targets["s1"].items == ("slot_count",) and targets["s1"].radius == 2.0
    assert targets["s1"].inward == (0.0, 0.0, -1.0)
    items = {c.id: c for c in build_checklist(with_slot)}
    assert items["slot_count"].en == "slot count: 1" and items["slot_count"].targets == ("s1",)
    assert "s1" not in items["hole_count"].targets  # only round holes are counted as holes


def test_an_invalid_model_gets_a_hint_that_names_the_usual_causes() -> None:
    from cadai_core.stations._text_y import build_failed_hint

    hint = build_failed_hint(
        "`result` is not a valid B-rep solid: a face outline crosses itself", None
    )
    assert "fillet" in hint.lower() and "üst üste" in hint and "is_valid" in hint
