"""ANALYSIS: a user's reply that CHANGES a value sends the AI back to update everything that
depends on it, before the summary is approved (found in the first real end-to-end run)."""

from __future__ import annotations

import pytest

from cadai_core.brief import DesignBrief, Hole
from cadai_core.contracts import RunStatus, StationId, StationStatus
from cadai_core.stations import _text as T
from cadai_core.stations.analysis import APPROVE_PREFIX, apply_answers
from tests.stations._x_fixtures import Rig, dim, plate

S = StationId
CONFIRM_Y = "brief.confirm.parameters.base_hole_y"
LIMIT = 1200


@pytest.fixture
def rig(store, clock) -> Rig:
    r = Rig(store, clock)
    r.text()
    r.advance()
    assert r.status() is StationStatus.WAITING_AGENT
    return r


def with_param(y: float, source: str = "inferred", *, y_in_points: float | None = None) -> dict:
    """A plate with one hole whose Y position follows the parameter ``base_hole_y``."""
    at = y if y_in_points is None else y_in_points
    brief = plate(holes=1)
    brief["parameters"] = [{"name": "base_hole_y", "label": "Taban delik Y", "dim": dim(y, source)}]
    brief["expectations"]["holes"][0]["position"] = [8, at, 5]
    brief["expectations"]["void_points"] = [[8, at, 2.5]]
    return brief


def ask_y(rig: Rig, y: float = 12.0) -> None:
    rig.submit_and_advance(with_param(y))
    assert [q.id for q in rig.questions()] == [CONFIRM_Y]


def approve_text(rig: Rig) -> str:
    (q,) = rig.questions()
    assert q.id.startswith(APPROVE_PREFIX), q
    return q.text


# =========================================================================== the change


def test_a_changed_value_asks_the_ai_to_update_before_the_user_approves(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "14"})
    assert rig.run.status is RunStatus.WAITING_AGENT  # not the approval question
    work = rig.run.station(S.ANALYSIS).latest.work[0]
    text = work.instructions
    assert work.id == "design_brief" and len(text) <= LIMIT
    assert "parameters.base_hole_y: 12 mm -> 14 mm" in text
    assert "ALL absolute positions" in text and "volume" in text and "derived value" in text
    assert "do not change any other value the user confirmed" in text
    assert "work_id:'design_brief'" in text


def test_the_update_names_positions_that_still_use_the_old_value(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "14"})
    text = rig.instructions()
    assert "holes.h1.position" in text and "void_points[0]" in text and "12" in text


def test_a_hole_that_declares_its_parameter_is_named_as_dependent(rig: Rig) -> None:
    brief = with_param(12)
    brief["expectations"]["holes"][0]["position_from"] = ["base_hole_y"]
    brief["expectations"]["holes"][0]["position"] = [8, 11.5, 5]  # no 12 in the numbers
    rig.submit_and_advance(brief)
    rig.answer({CONFIRM_Y: "14"})
    assert "holes.h1.position depends on base_hole_y" in rig.instructions()


def test_after_the_update_the_user_approves_the_new_summary(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "14"})
    rig.submit_and_advance(with_param(14))
    summary = approve_text(rig)
    assert "Taban delik Y: 14 mm" in summary and "(8,00; 14,00; 5,00)" in summary
    rig.answer({rig.questions()[0].id: "Onayla"})
    assert rig.status() is StationStatus.PASSED
    saved = DesignBrief.model_validate(rig.brief_artifact())
    (param,) = saved.parameters
    assert param.dim.value == 14 and param.dim.source.value == "user" and param.dim.confirmed
    assert saved.expectations.holes[0].position == (8, 14, 5)


def test_an_update_that_keeps_the_old_value_keeps_the_gate_closed(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "14"})
    rig.submit_and_advance(with_param(12))  # the AI ignored the change
    assert rig.status() is StationStatus.FAILED
    check = rig.checks()["brief.consistent.user_values"]
    assert check.required and not check.waivable and check.fix_station is S.ANALYSIS
    assert "Taban delik Y" in check.message and "14 mm" in check.message
    assert "12 mm" in check.message


def test_an_update_with_a_third_value_keeps_the_gate_closed(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "14"})
    rig.submit_and_advance(with_param(15, "user"))
    assert rig.status() is StationStatus.FAILED
    assert "brief.consistent.user_values" in rig.checks()


def test_a_plain_yes_does_not_cause_an_extra_round(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "Evet, 12 mm"})
    assert "Taban delik Y: 12 mm" in approve_text(rig)


def test_a_bare_yes_does_not_cause_an_extra_round(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "Evet"})
    assert rig.run.status is RunStatus.WAITING_USER


def test_a_second_change_after_a_finished_update_asks_again(rig: Rig) -> None:
    ask_y(rig, 12)
    rig.answer({CONFIRM_Y: "14"})
    updated = with_param(14)  # the update also brings a new estimate the user must confirm
    updated["parameters"].append({"name": "wing", "label": "Kanat", "dim": dim(3, "inferred")})
    rig.submit_and_advance(updated)
    assert [q.id for q in rig.questions()] == ["brief.confirm.parameters.wing"]
    rig.answer({"brief.confirm.parameters.wing": "4"})
    assert rig.run.status is RunStatus.WAITING_AGENT  # a new change, not a rejected update
    text = rig.instructions()
    assert "parameters.wing: 3 mm -> 4 mm" in text
    assert "parameters.base_hole_y:" not in text  # that one is done


def test_a_changed_hole_diameter_is_reported_with_both_values(rig: Rig) -> None:
    rig.submit_and_advance(plate(hole_source="inferred", holes=1))
    rig.answer({"brief.confirm.holes.h1.diameter": "4,8 mm"})
    text = rig.instructions()
    assert "holes.h1.diameter: 4.5 mm -> 4.8 mm" in text and len(text) <= LIMIT


def test_the_instructions_fit_the_limit_with_many_changes() -> None:
    changes = [
        T.Change(f"parameters.some_long_parameter_name_{i}", f"P{i}", 10.0 + i, 20.0 + i, "mm")
        for i in range(12)
    ]
    text = T.change_instructions(changes, ["holes.h1.position (8; 12; 5) uses 12"] * 4, [], [])
    assert len(text) <= LIMIT
    assert "some_long_parameter_name_0" in text and "work_id:'design_brief'" in text


# =========================================================================== apply_answers


def test_apply_answers_records_the_change() -> None:
    brief = DesignBrief.model_validate(with_param(12))
    applied = apply_answers(brief, {CONFIRM_Y: "14"})
    (change,) = applied.changes
    assert (change.path, change.old, change.new, change.unit) == (
        "parameters.base_hole_y",
        12.0,
        14.0,
        "mm",
    )
    assert apply_answers(brief, {CONFIRM_Y: "Evet, 12"}).changes == []
    assert apply_answers(brief, {CONFIRM_Y: "Evet"}).changes == []


# =========================================================================== the schema


def test_position_from_must_name_existing_parameters(rig: Rig) -> None:
    brief = with_param(12)
    brief["expectations"]["holes"][0]["position_from"] = ["nope"]
    rig.submit_and_advance(brief)
    assert rig.status() is StationStatus.FAILED
    message = rig.checks()["brief.schema.1"].message
    assert "position_from" in message or "nope" in message


def test_position_from_defaults_to_empty_and_old_briefs_still_validate() -> None:
    hole = Hole.model_validate({"id": "h", "diameter": dim(4), "position": [1, 2, 3]})
    assert hole.position_from == ()
    assert DesignBrief.model_validate(plate()).schema_version == 1
