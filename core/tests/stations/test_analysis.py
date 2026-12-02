"""ANALYSIS: every branch of the state machine, then whole flows through the real engine."""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import cadai_core
from cadai_core.brief import DesignBrief
from cadai_core.contracts import (
    ArtifactKind,
    CheckStatus,
    Question,
    RunStatus,
    StationId,
    StationStatus,
    WorkKind,
)
from cadai_core.stations import _text as T
from cadai_core.stations.analysis import (
    APPROVE_PREFIX,
    AnalysisStation,
    Reply,
    apply_answers,
    approve_id,
    brief_digest,
    check_consistency,
    is_approval,
    parse_reply,
)
from tests.stations._x_fixtures import FakeCtx, Rig, derived, dim, edit, many_estimates, plate

S = StationId
CONFIRM_H1 = "brief.confirm.holes.h1.diameter"
LIMIT = 1200


@pytest.fixture
def rig(store, clock) -> Rig:
    r = Rig(store, clock)
    r.text()
    return r


@pytest.fixture
def waiting(rig: Rig) -> Rig:
    """Run stopped at ANALYSIS asking the AI for the brief."""
    rig.advance()
    assert rig.status() is StationStatus.WAITING_AGENT
    return rig


def approve_question(rig: Rig) -> Question:
    (q,) = rig.questions()
    assert q.id.startswith(APPROVE_PREFIX), q
    return q


def finish(rig: Rig) -> None:
    """The brief in the rig is complete: approve it and expect the line to pass."""
    rig.answer({approve_question(rig).id: "Onayla"})
    assert rig.status() is StationStatus.PASSED


# =========================================================================== a. asking the AI


def test_without_a_submission_the_station_asks_the_ai_for_the_brief(waiting: Rig) -> None:
    run = waiting.run
    assert run.status is RunStatus.WAITING_AGENT
    (work,) = run.station(S.ANALYSIS).latest.work
    assert work.id == "design_brief" and work.kind is WorkKind.DESIGN_BRIEF
    text = work.instructions
    assert len(text) <= LIMIT
    ids = [a.id for a in waiting.store.get_artifacts(waiting.rid).values() if a.meta.get("input")]
    assert all(i in text for i in ids)
    assert "{action:'guide', topic:'brief'}" in text
    assert "inferred" in text and "0.5 mm" in text and "JSON" in text and "DesignBrief" in text
    assert "work_id:'design_brief'" in text


def test_initial_instructions_fit_the_limit_with_very_many_inputs(rig: Rig) -> None:
    for i in range(80):
        rig.text(f"girdi {i}")
    rig.advance()
    text = rig.instructions()
    assert len(text) <= LIMIT and "more" in text


# =========================================================================== b. schema errors


def test_json_that_does_not_parse_fails_with_a_corrective_check(waiting: Rig) -> None:
    waiting.submit_and_advance("{not json")
    assert waiting.status() is StationStatus.FAILED
    check = waiting.checks()["brief.schema.1"]
    assert check.status is CheckStatus.FAILED and not check.waivable
    assert check.fix_station is S.ANALYSIS and "satır 1" in check.message


def test_top_level_array_is_rejected(waiting: Rig) -> None:
    waiting.submit_and_advance("[1, 2]")
    assert "nesne" in waiting.checks()["brief.schema.1"].message


def test_submission_that_is_not_utf8_is_rejected(waiting: Rig) -> None:
    store, rid = waiting.store, waiting.rid
    art = store.add_submission(rid, S.ANALYSIS, "design_brief", "x", 1)
    store.artifact_path(rid, art).write_bytes(b"\xff\xfe\x00{")
    waiting.advance()
    assert "UTF-8" in waiting.checks()["brief.schema.1"].message


def test_each_validation_error_is_its_own_check_with_field_path_and_a_fix(waiting: Rig) -> None:
    bad = edit(
        plate(),
        **{
            "expectations.size": [dim(40), dim(20)],  # one dimension short
            "expectations.holes.0.diameter": {"value": 4.5},  # no source
            "route": "teleport",
            "bogus": 1,
        },
    )
    waiting.submit_and_advance(bad)
    checks = waiting.checks()
    messages = {c.id: c.message for c in checks.values()}
    assert any(m.startswith("expectations.size.2:") and "eksik" in m for m in messages.values())
    assert any(
        "expectations.holes.0.diameter.source:" in m and "eksik" in m for m in messages.values()
    )
    assert any("route:" in m and "parametric" in m for m in messages.values())
    assert any(m.startswith("bogus:") and "kaldırın" in m for m in messages.values())
    assert all(c.fix_station is S.ANALYSIS and not c.waivable for c in checks.values())
    assert all(c.fix_hint and "guide" in c.fix_hint for c in checks.values())
    assert all(i.startswith("brief.schema.") for i in checks)


def test_at_most_eight_schema_checks_and_the_rest_is_summarised(waiting: Rig) -> None:
    waiting.submit_and_advance({f"extra{i}": i for i in range(6)})  # 6 missing + 6 extra = 12
    latest = waiting.run.station(S.ANALYSIS).latest
    assert len(latest.gate.checks) == 8
    assert "12 hata" in latest.gate.summary and "ve 4 hata daha" in latest.gate.summary


def test_duplicate_parameter_names_are_a_schema_error(waiting: Rig) -> None:
    p = {"name": "w", "label": "W", "dim": dim(3)}
    waiting.submit_and_advance(edit(plate(), parameters=[p, p]))
    assert "duplicate parameter" in waiting.checks()["brief.schema.1"].message


def test_a_json_code_fence_is_tolerated(waiting: Rig) -> None:
    waiting.submit_and_advance("```json\n" + json.dumps(plate()) + "\n```")
    assert waiting.status() is StationStatus.WAITING_USER


def test_a_corrected_submission_after_a_schema_failure_continues(waiting: Rig) -> None:
    waiting.submit_and_advance("{oops")
    waiting.submit(plate())
    waiting.engine.retry(waiting.rid)
    assert waiting.status() is StationStatus.WAITING_USER
    approve_question(waiting)


# =========================================================================== c. consistency

INCONSISTENT = {
    "holes_in_box": edit(plate(), **{"expectations.holes.0.position": [100, 10, 5]}),
    "volume": edit(plate(), **{"expectations.volume_mm3": 4001}),
    "hole_fit": edit(plate(), **{"expectations.holes.0.diameter": dim(25)}),
    "tolerance": edit(plate(), **{"expectations.size.0": dim(40, tol=40)}),
    "positive": edit(plate(), **{"expectations.size.2": dim(-5)}),
    "points_in_box": edit(plate(), **{"expectations.solid_points": [[20, 16, 50]]}),
    "points_overlap": edit(
        plate(),
        **{
            "expectations.solid_points": [[20, 10, 2.5]],
            "expectations.void_points": [[20, 10, 2.5]],
        },
    ),
    "question_ids": edit(plate(), open_questions=[{"id": "brief.x", "text": "Soru?"}]),
}


@pytest.mark.parametrize("rule", sorted(INCONSISTENT))
def test_inconsistent_brief_keeps_the_gate_closed(waiting: Rig, rule: str) -> None:
    waiting.submit_and_advance(INCONSISTENT[rule])
    assert waiting.status() is StationStatus.FAILED
    check = waiting.checks()[f"brief.consistent.{rule}"]
    assert check.status is CheckStatus.FAILED and check.required
    assert check.fix_station is S.ANALYSIS and check.fix_hint


def test_a_brief_with_a_hole_outside_the_part_and_a_volume_above_the_box_names_both(
    waiting: Rig,
) -> None:
    bad = edit(
        plate(), **{"expectations.holes.0.position": [100, 10, 5], "expectations.volume_mm3": 9999}
    )
    waiting.submit_and_advance(bad)
    checks = waiting.checks()
    assert {"brief.consistent.holes_in_box", "brief.consistent.volume"} <= set(checks)
    assert "h1" in checks["brief.consistent.holes_in_box"].message
    assert "9999" in checks["brief.consistent.volume"].message


def test_non_finite_numbers_are_caught(waiting: Rig) -> None:
    content = json.dumps(plate()).replace('"value": 40', '"value": NaN', 1)
    waiting.submit_and_advance(content)
    assert "brief.consistent.finite" in waiting.checks()


def test_a_solid_block_may_have_exactly_the_box_volume(store, clock) -> None:
    rig = Rig(store, clock)
    rig.text("40x20x5 mm dolu blok")
    rig.advance()
    block = edit(
        plate(holes=0),
        summary="40x20x5 mm dolu blok.",
        **{"expectations.volume_mm3": 4000.0},
    )
    rig.submit_and_advance(block)
    assert rig.status() is StationStatus.WAITING_USER


def test_without_bbox_min_positions_are_not_checked_but_it_is_only_a_note(waiting: Rig) -> None:
    brief = plate()
    del brief["expectations"]["bbox_min"]
    brief["expectations"]["holes"][0]["position"] = [100, 10, 5]  # would be outside
    waiting.submit_and_advance(brief)
    assert waiting.status() is StationStatus.WAITING_USER
    finish(waiting)
    check = waiting.checks()["brief.consistent.box_position"]
    assert check.status is CheckStatus.NOT_CHECKED and not check.required


def test_a_hole_without_a_void_point_is_a_warning_not_a_blocker(waiting: Rig) -> None:
    brief = edit(plate(), **{"expectations.void_points": [[32, 10, 2.5]]})  # nothing in h1
    waiting.submit_and_advance(brief)
    finish(waiting)
    check = waiting.checks()["brief.consistent.hole_probe"]
    assert check.status is CheckStatus.FAILED and not check.required
    assert "h1" in check.message and "boydan boya" in check.message
    assert waiting.run.status is RunStatus.COMPLETED


def test_a_probe_point_near_a_surface_is_a_warning(waiting: Rig) -> None:
    brief = edit(plate(), **{"expectations.solid_points": [[20, 16, 0.2]]})
    waiting.submit_and_advance(brief)
    finish(waiting)
    check = waiting.checks()["brief.consistent.points_margin"]
    assert not check.required and check.status is CheckStatus.FAILED


def test_parametric_route_with_only_a_model_file_is_a_warning(store, clock) -> None:
    rig = Rig(store, clock)
    rig.file("part.stl", b"solid x\nendsolid x\n")
    rig.advance()
    rig.submit_and_advance(derived(plate()))
    finish(rig)
    check = rig.checks()["brief.consistent.route_inputs"]
    assert not check.required and check.status is CheckStatus.FAILED
    assert "parametric" in check.message


def test_consistency_of_a_plain_plate_has_nothing_to_report() -> None:
    brief = DesignBrief.model_validate(plate())
    assert check_consistency(brief) == []


# =========================================================================== d. questions


def test_an_estimated_hole_diameter_is_asked_as_one_concrete_question(waiting: Rig) -> None:
    waiting.submit_and_advance(plate(hole_source="inferred", holes=1))
    assert waiting.status() is StationStatus.WAITING_USER
    (q,) = waiting.questions()
    assert q.id == CONFIRM_H1
    assert q.text == (
        "Delik h1 çapı 4,5 mm olarak tahmin edildi. Doğru mu? "
        "Doğruysa seçeneği seçin; değilse doğru değeri yazın (ör. 4,8 mm)."
    )
    assert q.options == ("Evet, 4,5 mm",) and q.unit == "mm"


def test_open_questions_come_first_and_verbatim(waiting: Rig) -> None:
    open_q = {"id": "material", "text": "Hangi malzeme?", "options": ["PLA", "PETG"], "unit": None}
    brief = edit(plate(hole_source="inferred", holes=1), open_questions=[open_q])
    waiting.submit_and_advance(brief)
    first, second = waiting.questions()
    assert (first.id, first.text, first.options) == ("material", "Hangi malzeme?", ("PLA", "PETG"))
    assert second.id == CONFIRM_H1


def test_an_angle_is_asked_in_degrees(waiting: Rig) -> None:
    brief = plate()
    brief["parameters"] = [
        {"name": "tilt", "label": "Eğim", "dim": dim(45, "inferred", unit="deg")}
    ]
    waiting.submit_and_advance(brief)
    (q,) = waiting.questions()
    assert q.id == "brief.confirm.parameters.tilt" and q.unit == "deg"
    assert "Eğim 45° olarak tahmin edildi" in q.text and q.options == ("Evet, 45°",)


def test_non_critical_estimates_are_not_asked(waiting: Rig) -> None:
    brief = edit(plate(), **{"expectations.holes.0.diameter": dim(4.5, "inferred", critical=False)})
    waiting.submit_and_advance(brief)
    approve_question(waiting)


# =========================================================================== reading replies


@pytest.mark.parametrize(
    ("text", "unit", "expected"),
    [
        ("Evet", "mm", Reply(None, "confirm")),
        ("EVET.", "mm", Reply(None, "confirm")),
        ("tamam", "mm", Reply(None, "confirm")),
        ("Evet, 4,5 mm", "mm", Reply(4.5, "confirm")),
        ("evet 4.5", "mm", Reply(4.5, "confirm")),
        ("4,8 mm", "mm", Reply(4.8, "number")),
        ("4.8", "mm", Reply(4.8, "number")),
        ("4,8mm", "mm", Reply(4.8, "number")),
        ("  12 ", "mm", Reply(12.0, "number")),
        ("0,48 cm", "mm", Reply(4.8, "number")),
        ("45°", "deg", Reply(45.0, "number")),
        ("evet, 45 derece", "deg", Reply(45.0, "confirm")),
        ("-30", "deg", Reply(-30.0, "number")),
        ("belki", "mm", None),
        ("hayır", "mm", None),
        ("evet ama 5 olsun", "mm", None),
        ("0", "mm", None),
        ("-3 mm", "mm", None),
        ("−3 mm", "mm", None),
        ("4,8 inç", "mm", None),
        ("5 mm", "deg", None),
        ("1,2,3", "mm", None),
    ],
)
def test_parse_reply(text: str, unit: str, expected: Reply | None) -> None:
    assert parse_reply(text, unit) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Onayla", True),
        ("ONAYLA", True),
        ("onaylıyorum", True),
        ("ONAYLIYORUM", True),
        ("Evet", True),
        ("Onayla ama 5 mm olsun", False),
        ("hayır", False),
        ("kalınlığı artır", False),
    ],
)
def test_is_approval(text: str, expected: bool) -> None:
    assert is_approval(text) is expected


# =========================================================================== flows (engine)


def test_flow_1_a_complete_user_brief_is_approved_and_the_line_completes(waiting: Rig) -> None:
    waiting.submit_and_advance(plate())
    assert (
        waiting.status() is StationStatus.WAITING_USER
        and waiting.run.status is RunStatus.WAITING_USER
    )
    q = approve_question(waiting)
    assert q.options == ("Onayla",)
    waiting.answer({q.id: "Onayla"})
    run = waiting.run
    assert run.station(S.ANALYSIS).status is StationStatus.PASSED
    assert run.status is RunStatus.COMPLETED and run.route.value == "parametric"
    checks = waiting.checks()
    assert {"brief.valid", "brief.consistent", "brief.ready", "brief.approved"} <= set(checks)
    assert all(c.status is CheckStatus.PASSED for c in checks.values() if c.required)
    kinds = {
        a.kind
        for a in waiting.store.get_artifacts(waiting.rid).values()
        if a.station is S.ANALYSIS and a.kind is not ArtifactKind.SUBMISSION
    }
    assert kinds == {ArtifactKind.DESIGN_BRIEF, ArtifactKind.REPORT}
    saved = DesignBrief.model_validate(waiting.brief_artifact())
    assert saved.ready and saved.title == "Plaka 40x20x5"


def test_the_human_readable_report_is_turkish_markdown(waiting: Rig) -> None:
    waiting.submit_and_advance(plate())
    finish(waiting)
    report = next(
        a
        for a in waiting.store.get_artifacts(waiting.rid).values()
        if a.station is S.ANALYSIS and a.meta.get("report") == "brief"
    )
    text = waiting.store.artifact_path(waiting.rid, report).read_text()
    assert text.startswith("# Plaka 40x20x5")
    for part in (
        "## Ana ölçüler",
        "X 40 mm, Y 20 mm, Z 5 mm",
        "## Delikler",
        "## Varsayımlar",
        "Malzeme PLA",
    ):
        assert part in text


def test_flow_2_an_estimate_is_confirmed_and_recorded_as_the_users(waiting: Rig) -> None:
    waiting.submit_and_advance(plate(hole_source="inferred", holes=1))
    waiting.answer({CONFIRM_H1: "Evet, 4,5 mm"})
    assert waiting.status() is StationStatus.WAITING_USER
    finish(waiting)
    hole = waiting.brief_artifact()["expectations"]["holes"][0]["diameter"]
    assert hole["source"] == "user" and hole["confirmed"] is True and hole["value"] == 4.5


def test_flow_3_a_number_reply_replaces_the_value(waiting: Rig) -> None:
    waiting.submit_and_advance(plate(hole_source="inferred", holes=1))
    waiting.answer({CONFIRM_H1: "4,8 mm"})
    # the AI is first asked to carry the new value through the brief (see test_analysis_change)
    assert waiting.run.status is RunStatus.WAITING_AGENT
    waiting.submit_and_advance(
        edit(plate(holes=1), **{"expectations.holes.0.diameter": dim(4.8, "inferred")})
    )
    finish(waiting)
    hole = waiting.brief_artifact()["expectations"]["holes"][0]["diameter"]
    assert hole["value"] == 4.8 and hole["source"] == "user" and hole["confirmed"] is True


def test_flow_4_an_unintelligible_reply_is_asked_again_with_a_note(waiting: Rig) -> None:
    waiting.submit_and_advance(plate(hole_source="inferred", holes=1))
    waiting.answer({CONFIRM_H1: "bilmiyorum valla"})
    (q,) = waiting.questions()
    assert q.id == CONFIRM_H1
    assert q.text.startswith("Yanıtınız anlaşılamadı («bilmiyorum valla»).")
    assert "Delik h1 çapı 4,5 mm olarak tahmin edildi" in q.text
    waiting.answer({CONFIRM_H1: "5"})
    waiting.submit_and_advance(
        edit(plate(holes=1), **{"expectations.holes.0.diameter": dim(5, "inferred")})
    )
    finish(waiting)
    assert waiting.brief_artifact()["expectations"]["holes"][0]["diameter"]["value"] == 5.0


def test_flow_5_an_open_question_goes_to_the_ai_with_the_reply_verbatim(waiting: Rig) -> None:
    open_q = {"id": "mount", "text": "Duvara nasıl takılacak?", "options": [], "unit": None}
    waiting.submit_and_advance(edit(plate(), open_questions=[open_q]))
    assert [q.id for q in waiting.questions()] == ["mount"]
    reply = "M4 vida ile, başları gömme olsun"
    waiting.answer({"mount": reply})
    assert waiting.run.status is RunStatus.WAITING_AGENT
    text = waiting.instructions()
    assert reply in text and "Duvara nasıl takılacak?" in text and len(text) <= LIMIT
    waiting.submit_and_advance(edit(plate(), assumptions=["M4 gömme başlı vida"]))
    assert waiting.status() is StationStatus.WAITING_USER
    finish(waiting)


def test_flow_5b_an_answered_question_that_the_ai_leaves_open_asks_the_ai_again(
    waiting: Rig,
) -> None:
    open_q = {"id": "mount", "text": "Nasıl takılacak?"}
    brief = edit(plate(), open_questions=[open_q])
    waiting.submit_and_advance(brief)
    waiting.answer({"mount": "vida"})
    waiting.engine.advance(waiting.rid)  # AI did not submit anything new
    assert waiting.run.status is RunStatus.WAITING_AGENT
    waiting.submit_and_advance(brief)  # same brief, question still listed
    assert waiting.run.status is RunStatus.WAITING_AGENT


def test_flow_5c_confirmed_values_are_listed_in_the_revision_request(waiting: Rig) -> None:
    open_q = {"id": "mount", "text": "Nasıl takılacak?"}
    brief = edit(plate(hole_source="inferred", holes=1), open_questions=[open_q])
    waiting.submit_and_advance(brief)
    waiting.answer({CONFIRM_H1: "4,8", "mount": "vida"})
    text = waiting.instructions()
    assert "holes.h1.diameter=4.8" in text and "vida" in text


def test_flow_6_a_correction_goes_to_the_ai_and_the_new_brief_is_approved_again(
    waiting: Rig,
) -> None:
    waiting.submit_and_advance(plate())
    first = approve_question(waiting)
    waiting.answer({first.id: "Plaka 6 mm kalın olsun"})
    assert waiting.run.status is RunStatus.WAITING_AGENT
    assert "Plaka 6 mm kalın olsun" in waiting.instructions()
    waiting.submit_and_advance(edit(plate(), **{"expectations.size.2": dim(6)}))
    second = approve_question(waiting)
    assert second.id != first.id and "Z 6 mm" in second.text
    finish(waiting)


def test_flow_6b_resubmitting_the_same_brief_does_not_count_as_a_correction(waiting: Rig) -> None:
    waiting.submit_and_advance(plate())
    q = approve_question(waiting)
    waiting.answer({q.id: "daha ince olsun"})
    waiting.submit_and_advance(plate())
    assert waiting.run.status is RunStatus.WAITING_AGENT


def test_flow_7_changing_a_value_the_user_confirmed_keeps_the_gate_closed(waiting: Rig) -> None:
    waiting.submit_and_advance(plate(hole_source="inferred", holes=1))
    waiting.answer({CONFIRM_H1: "Evet, 4,5 mm"})
    q = approve_question(waiting)
    sneaky = edit(
        plate(hole_source="inferred", holes=1),
        **{"expectations.holes.0.diameter": dim(5.0, "inferred")},
    )
    waiting.submit(sneaky)  # the AI quietly changes the confirmed value
    waiting.answer({q.id: "Onayla"})
    assert waiting.status() is StationStatus.FAILED
    check = waiting.checks()["brief.consistent.user_values"]
    assert check.required and not check.waivable and check.fix_station is S.ANALYSIS
    assert "onayladığı değer değiştirilmiş" in check.message
    assert "4,5 mm" in check.message and "5 mm" in check.message


def test_flow_7b_a_forged_user_value_that_differs_from_the_numeric_reply_is_caught(
    waiting: Rig,
) -> None:
    waiting.submit_and_advance(plate(hole_source="inferred", holes=1))
    waiting.answer({CONFIRM_H1: "4,8 mm"})
    assert waiting.run.status is RunStatus.WAITING_AGENT
    forged = edit(plate(holes=1), **{"expectations.holes.0.diameter": dim(5.5, "user")})
    waiting.submit_and_advance(forged)
    assert waiting.status() is StationStatus.FAILED
    assert "brief.consistent.user_values" in waiting.checks()


def test_flow_7c_after_user_feedback_the_ai_may_change_a_confirmed_estimate_and_it_is_asked_again(
    waiting: Rig,
) -> None:
    open_q = {"id": "mount", "text": "Nasıl takılacak?"}
    first = edit(plate(hole_source="inferred", holes=1), open_questions=[open_q])
    waiting.submit_and_advance(first)
    waiting.answer({CONFIRM_H1: "Evet, 4,5 mm", "mount": "M5 vida"})
    revised = edit(
        plate(hole_source="inferred", holes=1),
        **{"expectations.holes.0.diameter": dim(5.5, "inferred")},
    )
    waiting.submit_and_advance(revised)
    (q,) = waiting.questions()
    assert q.id == CONFIRM_H1 and "5,5 mm" in q.text


def test_flow_8_schema_errors_then_a_fix_runs_on(waiting: Rig) -> None:
    waiting.submit_and_advance(edit(plate(), route="nowhere"))
    assert waiting.status() is StationStatus.FAILED
    waiting.submit(plate())
    waiting.engine.retry(waiting.rid)
    assert waiting.status() is StationStatus.WAITING_USER


def test_flow_10_nine_estimates_are_asked_in_two_rounds_of_at_most_five(waiting: Rig) -> None:
    waiting.submit_and_advance(many_estimates(9))
    first = waiting.questions()
    assert [q.id for q in first] == [f"brief.confirm.parameters.p{i}" for i in range(5)]
    waiting.answer({q.id: "Evet" for q in first})
    second = waiting.questions()
    assert [q.id for q in second] == [f"brief.confirm.parameters.p{i}" for i in range(5, 9)]
    waiting.answer({q.id: "evet" for q in second})
    approve_question(waiting)


def test_without_approval_the_line_passes_once_the_brief_is_ready(store, clock) -> None:
    rig = Rig(store, clock, require_approval=False)
    rig.text()
    rig.advance()
    rig.submit_and_advance(plate())
    assert rig.status() is StationStatus.PASSED
    assert "istenmiyor" in rig.checks()["brief.approved"].message


def test_a_submission_made_while_the_user_is_asked_is_what_counts(waiting: Rig) -> None:
    waiting.submit_and_advance(plate())
    old = approve_question(waiting)
    waiting.submit(edit(plate(), **{"expectations.size.0": dim(50, "derived")}))
    waiting.engine.retry(waiting.rid)
    new = approve_question(waiting)
    assert new.id != old.id and "X 50 mm" in new.text


def test_approval_question_text(waiting: Rig) -> None:
    waiting.submit_and_advance(plate())
    q = approve_question(waiting)
    lines = q.text.splitlines()
    assert lines[0] == "Plaka 40x20x5"
    for part in (
        "40x20x5 mm plaka, boydan boya delikli.",
        "Ana ölçüler",
        "X 40 mm, Y 20 mm, Z 5 mm",
        "Delikler",
        "- h1: Ø4,5 mm, konum (8,00; 10,00; 5,00), boydan boya",
        "Varsayımlar",
        "- Malzeme PLA",
    ):
        assert part in q.text
    assert q.text.endswith(
        'Bu özet doğru mu? Doğruysa "Onayla" seçeneğini seçin; değilse neyin değişmesi gerektiğini yazın.'
    )


# =========================================================================== instruction limits


def test_revision_instructions_fit_the_limit_in_the_worst_case(waiting: Rig) -> None:
    questions = [{"id": f"q{i}", "text": "Çok uzun bir soru metni " * 20} for i in range(4)]
    waiting.submit_and_advance(
        edit(plate(hole_source="inferred", holes=1), open_questions=questions)
    )
    answers = {q.id: "yanıt " * 400 for q in waiting.questions()}
    answers[CONFIRM_H1] = "4,8"
    waiting.answer(answers)
    assert waiting.run.status is RunStatus.WAITING_AGENT
    text = waiting.instructions()
    assert len(text) <= LIMIT
    assert "holes.h1.diameter=4.8" in text or "…" in text


def test_a_huge_correction_still_fits(waiting: Rig) -> None:
    waiting.submit_and_advance(plate())
    waiting.answer({approve_question(waiting).id: "x" * 20_000})
    assert len(waiting.instructions()) <= LIMIT


def test_revision_instructions_function_bounds() -> None:
    long = ["a" * 5000] * 30
    assert len(T.revision_instructions(long, ["k=1"] * 500)) <= LIMIT
    assert len(T.initial_instructions([f"a_{i:024d}" for i in range(500)])) <= LIMIT


# =========================================================================== the guide


GUIDE = Path(cadai_core.__file__).parent / "guides" / "brief.md"


def guide_example() -> dict:
    text = GUIDE.read_text(encoding="utf-8")
    block = text.split("```json\n", 1)[1].split("\n```", 1)[0]
    return json.loads(block)


def test_the_guide_fits_the_limit() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert len(text) <= 3000 and len(text.encode()) <= 3000


def test_the_guide_example_is_a_valid_consistent_brief_without_warnings() -> None:
    brief = DesignBrief.model_validate(guide_example())
    assert check_consistency(brief) == []
    assert brief.ready


def test_the_guide_example_runs_through_the_station(waiting: Rig) -> None:
    waiting.submit_and_advance(guide_example())
    approve_question(waiting)


def test_the_guide_mentions_what_the_instructions_promise() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    for word in (
        "inferred",
        "bbox_min",
        "0.5 mm",
        "void_point",
        "placement",
        "tol 0.2",
        "open_questions",
    ):
        assert word in text


# =========================================================================== state derivation


def test_an_approval_of_an_older_brief_never_counts_for_a_changed_one(tmp_path) -> None:
    ctx = FakeCtx(tmp_path)
    ctx.put_text_input("40x20x5 mm plaka, Ø4,5 mm delikler")
    old = DesignBrief.model_validate(plate())
    ctx.answers[approve_id(old)] = "Onayla"
    ctx.put_submission("design_brief", json.dumps(edit(plate(), title="Başka başlık")))
    out = AnalysisStation().run(ctx)
    (q,) = out.questions
    assert q.id != approve_id(old) and q.id.startswith(APPROVE_PREFIX)
    ctx.put_submission("design_brief", json.dumps(plate()))
    assert AnalysisStation().run(ctx).gate.passed


def test_apply_answers_confirms_and_overrides() -> None:
    brief = DesignBrief.model_validate(many_estimates(3))
    assert len(brief.unconfirmed()) == 3
    done = apply_answers(
        brief, {"brief.confirm.parameters.p0": "evet", "brief.confirm.parameters.p1": "7,5 mm"}
    )
    assert done.brief.unconfirmed() == ("parameters.p2",)
    p1 = done.brief.parameters[1].dim
    assert (p1.value, p1.source.value, p1.confirmed) == (7.5, "user", True)
    assert done.misunderstood == {} and done.violations == []
    assert math.isclose(done.brief.parameters[0].dim.value, 1.0)


# =========================================================================== properties

PROP = settings(
    max_examples=80,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

sources = st.sampled_from(["user", "standard", "derived", "inferred", "inferred"])
values = st.floats(min_value=0.5, max_value=18, allow_nan=False).map(lambda v: round(v, 2))


@st.composite
def dims(draw, *, unit: str = "mm"):
    d = {
        "value": draw(values),
        "source": draw(sources),
        "critical": draw(st.booleans()),
    }
    if d["source"] == "inferred" and draw(st.booleans()):
        d["confirmed"] = True
    return d


@st.composite
def briefs(draw):
    """Consistent briefs with random provenance, parameters and open questions."""
    b = plate(holes=draw(st.integers(0, 3)))
    for hole in b["expectations"]["holes"]:
        hole["diameter"] = draw(dims())
    b["parameters"] = [
        {"name": f"p{i}", "label": f"P{i}", "dim": draw(dims())}
        for i in range(draw(st.integers(0, 6)))
    ]
    b["expectations"]["size"] = [
        {**dim(40, draw(sources)), "critical": draw(st.booleans())},
        dim(20),
        dim(5),
    ]
    b["open_questions"] = [
        {"id": f"oq{i}", "text": f"Soru {i}?"} for i in range(draw(st.integers(0, 3)))
    ]
    return b


replies = st.one_of(
    st.just("Evet"),
    st.just("evet"),
    st.sampled_from(["4,8 mm", "7", "0.9", "12,25 mm", "belki", "hayır", "-3", ""]),
    st.text(max_size=30),
)


def drive(brief: dict, picks: list[str], *, require_approval: bool = True):
    """Simulate user and AI against the bare station. Returns (ctx, outcome of the last run)."""
    with tempfile.TemporaryDirectory() as tmp:
        ctx = FakeCtx(Path(tmp))
        station = AnalysisStation(require_approval=require_approval)
        ctx.put_submission("design_brief", json.dumps(brief))
        out = None
        feed = iter(picks)
        for _ in range(40):
            ctx.next_attempt()
            out = station.run(ctx)
            if out.gate is not None:
                break
            if out.work:
                # The AI settles the open questions and resubmits.
                settled = {**brief, "open_questions": []}
                brief = settled
                ctx.put_submission("design_brief", json.dumps(settled))
                continue
            assert 1 <= len(out.questions) <= 5
            for q in out.questions:
                if q.id.startswith(APPROVE_PREFIX):
                    ctx.answers[q.id] = next(feed, "Onayla")
                else:
                    ctx.answers[q.id] = next(feed, "Evet")
        passed = out is not None and out.gate is not None and out.gate.passed
        saved = (
            DesignBrief.model_validate_json(
                ctx.artifact_path(
                    next(a for a in ctx.added if a.kind is ArtifactKind.DESIGN_BRIEF)
                ).read_bytes()
            )
            if passed
            else None
        )
        return dict(ctx.answers), out, saved


@PROP
@given(briefs(), st.lists(replies, max_size=30))
def test_property_a_brief_that_is_not_ready_or_not_approved_never_passes(brief, picks) -> None:
    answers, _out, saved = drive(brief, picks)
    if saved is None:
        return
    assert saved.ready and not saved.open_questions and not saved.unconfirmed()
    said = answers.get(approve_id(saved), "")
    assert is_approval(said), "passed without an approval of exactly this brief"


@PROP
@given(briefs(), st.lists(replies, max_size=30))
def test_property_without_approval_only_readiness_matters(brief, picks) -> None:
    _, _, saved = drive(brief, picks, require_approval=False)
    if saved is not None:
        assert saved.ready


@PROP
@given(briefs(), st.data())
def test_property_valid_answers_shrink_the_unconfirmed_set(brief, data) -> None:
    parsed = DesignBrief.model_validate(brief)
    before = parsed.unconfirmed()
    chosen = {p for p in before if data.draw(st.booleans())}
    answers = {}
    for path in chosen:
        answers[f"brief.confirm.{path}"] = data.draw(
            st.sampled_from(["Evet", "evet", "6,5 mm", "3.25", "0,8 cm"])
        )
    applied = apply_answers(parsed, answers)
    after = applied.brief.unconfirmed()
    assert set(after) == set(before) - chosen
    assert len(after) == len(before) - len(chosen)
    assert applied.violations == [] and applied.misunderstood == {}


@PROP
@given(briefs(), st.data())
def test_property_misunderstood_answers_change_nothing(brief, data) -> None:
    parsed = DesignBrief.model_validate(brief)
    answers = {
        f"brief.confirm.{p}": data.draw(st.sampled_from(["belki", "hayır", "ne bileyim", "x1"]))
        for p in parsed.unconfirmed()
    }
    applied = apply_answers(parsed, answers)
    assert applied.brief == parsed
    assert set(applied.misunderstood) == set(parsed.unconfirmed())


@PROP
@given(briefs(), st.floats(min_value=1.1, max_value=3, allow_nan=False))
def test_property_question_ids_depend_on_the_structure_not_on_the_values(brief, factor) -> None:
    def asked(b: dict) -> list[str]:
        b = derived(b)  # a value's being asked about depends on the user's words, not on this
        with tempfile.TemporaryDirectory() as tmp:
            ctx = FakeCtx(Path(tmp))
            ctx.put_submission("design_brief", json.dumps(b))
            out = AnalysisStation().run(ctx)
            again = AnalysisStation().run(ctx)
            ids = [q.id for q in out.questions]
            assert ids == [q.id for q in again.questions]  # same state, same questions
            return ids

    scaled = json.loads(json.dumps(brief))
    for p in scaled["parameters"]:
        p["dim"]["value"] = round(p["dim"]["value"] * factor, 3)
    for h in scaled["expectations"]["holes"]:
        h["diameter"]["value"] = round(min(h["diameter"]["value"] * factor, 19), 3)
    first, second = asked(brief), asked(scaled)
    if (
        first
        and not first[0].startswith(APPROVE_PREFIX)
        and not second[0].startswith(APPROVE_PREFIX)
    ):
        assert first == second


@PROP
@given(briefs())
def test_property_the_digest_is_stable_and_content_sensitive(brief) -> None:
    a = DesignBrief.model_validate(brief)
    b = DesignBrief.model_validate(json.loads(json.dumps(brief)))
    assert brief_digest(a) == brief_digest(b)
    changed = DesignBrief.model_validate({**brief, "title": brief["title"] + "!"})
    assert brief_digest(changed) != brief_digest(a)
