"""FEEDBACK: suggestions from measured facts, the one question, and the rules that make "apply"
safe (the gate stays until the right station re-ran; nothing is applied or asked twice; three
rounds at most). The flow tests use the real slicer; the suggestion rules are tested as pure
functions over synthetic reports."""

from __future__ import annotations

import json

import pytest
import trimesh
from shapely.geometry import Polygon

from cadai_core.backends.api import PrinterLimits, ProfileKind, ProfileRef, SliceReport
from cadai_core.contracts import CheckStatus, StationId
from cadai_core.printing import Suggestion, SuggestionKind
from cadai_core.stations import feedback as fb
from cadai_core.stations._print_io import SliceDoc

from ._print_env import Env, finish
from ._print_support import SimpleAnalyzer, pick_setup

S = StationId


# --------------------------------------------------------------------------- the pure rules


def t_mesh(tmp_path):
    """A T: a 40 x 10 x 6 bar on an 8 x 10 x 24 stem (one watertight mesh, stem on the bed)."""
    pts = [(-20, 24), (20, 24), (20, 30), (-20, 30), (-20, 24)]
    outline = Polygon(
        [(-4, 0), (4, 0), (4, 24), (20, 24), (20, 30), (-20, 30), (-20, 24), (-4, 24)]
    )
    assert pts
    mesh = trimesh.creation.extrude_polygon(outline, 10)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(1.5707963, [1, 0, 0]))
    mesh.apply_translation([0, 10 - mesh.bounds[0][1] - 10, 0])
    mesh.apply_translation([0, 0, -mesh.bounds[0][2]])
    path = tmp_path / "t.stl"
    mesh.export(path)
    return path


def _refs():
    return (
        ProfileRef(kind=ProfileKind.MACHINE, vendor="V", name="M"),
        ProfileRef(kind=ProfileKind.FILAMENT, vendor="V", name="F"),
        ProfileRef(kind=ProfileKind.PROCESS, vendor="V", name="P"),
    )


def make_doc(*, time_s=3600.0, support_fraction=0.0, layer=0.2) -> SliceDoc:
    filament = 4000.0
    support = filament * support_fraction
    return SliceDoc(
        report=SliceReport(
            print_time_s=time_s,
            filament_mm=filament,
            filament_g=12.0,
            layers=150,
            support_used=support > 0,
            support_filament_mm=support,
        ),
        slicer_version="2.5.3",
        machine="M",
        filament="F",
        process="P",
        bed_type="Textured PEI Plate",
        overrides={},
        override_reasons={},
        orientation_rpy_deg=(0.0, 0.0, 0.0),
        stl_sha256="0" * 64,
        gcode_sha256="1" * 64,
        verified=True,
        mismatches=[],
        warnings=[],
        height_mm=30.0,
        layer_height_mm=layer,
    )


def make_report(tmp_path, *, brim_warning=False):
    machine, filament, process = _refs()
    from cadai_core.printing import PrintSetup

    setup = PrintSetup(
        machine=machine, filament=filament, process=process, bed_type="Textured PEI Plate"
    )
    limits = PrinterLimits(
        build_volume_mm=(250, 210, 220),
        nozzle_diameter_mm=0.4,
        line_width_mm=0.42,
        layer_height_mm=0.2,
        bed_type="Textured PEI Plate",
    )
    analyzer = SimpleAnalyzer(brim_warning=brim_warning)
    mesh = t_mesh(tmp_path)
    report = analyzer(mesh, setup, limits)
    # the user's pick is the worse orientation (as modelled): the analyzer ranked it last
    as_modelled = next(o for o in report.orientations if o.rpy_deg == (0.0, 0.0, 0.0))
    return report.model_copy(update={"chosen": as_modelled})


def test_a_t_part_modelled_upright_has_a_support_free_orientation(tmp_path) -> None:
    report = make_report(tmp_path)
    flipped = next(o for o in report.orientations if o.rpy_deg == (180.0, 0.0, 0.0))
    assert report.chosen.support_volume_mm3 > 5000 and flipped.support_volume_mm3 == pytest.approx(
        0
    )


def test_much_support_suggests_the_measured_orientation_with_numbers(tmp_path) -> None:
    report = make_report(tmp_path)
    doc = make_doc(support_fraction=0.38)
    got = fb.build_suggestions(doc, report, False, None)
    orient = next(s for s in got if s.kind is SuggestionKind.ORIENTATION)
    assert orient.id == "fb.orient.180_0_0" and orient.change["rpy_deg"] == [180.0, 0.0, 0.0]
    assert "baş aşağı" in orient.title and "%38" in orient.why
    assert "cm³ -> 0,0 cm³ (desteksiz)" in orient.effect
    assert not any(s.kind is SuggestionKind.DESIGN for s in got)


def test_little_support_suggests_nothing(tmp_path) -> None:
    report = make_report(tmp_path)
    assert fb.build_suggestions(make_doc(support_fraction=0.10), report, False, None) == []
    assert fb.build_suggestions(make_doc(support_fraction=0.0), report, False, None) == []


def test_a_design_change_is_suggested_when_no_orientation_helps(tmp_path) -> None:
    report = make_report(tmp_path)
    only_bad = [o for o in report.orientations if o.rpy_deg == (0.0, 0.0, 0.0)]
    report = report.model_copy(update={"orientations": tuple(only_bad)})
    got = fb.build_suggestions(make_doc(support_fraction=0.4), report, False, None)
    assert [s.kind for s in got] == [SuggestionKind.DESIGN]
    assert got[0].change["station"] == "build" and "chamfer" in got[0].change["hint"]
    assert "%40" in got[0].why and "mm²" in got[0].why


def test_an_orientation_note_is_repeated_in_the_suggestion(tmp_path) -> None:
    report = make_report(tmp_path)
    got = fb.build_suggestions(make_doc(support_fraction=0.4), report, False, "taban düz kalsın")
    assert "taban düz kalsın" in got[0].why


def test_a_long_print_suggests_a_coarser_layer_within_the_nozzle_limit(tmp_path) -> None:
    report = make_report(tmp_path)
    got = fb.build_suggestions(make_doc(time_s=5 * 3600.0), report, False, None)
    layer = next(s for s in got if s.change.get("key") == "layer_height")
    assert layer.change["value"] == 0.28 and layer.id == "fb.layer.0.28"
    assert "0,20 mm yerine 0,28 mm" in layer.title and "5 sa" in layer.why
    assert "tahmin" in layer.effect and "3 sa 34 dk" in layer.effect  # 5 h * 0.2 / 0.28
    # already at the nozzle's limit: nothing left to suggest
    assert fb.build_suggestions(make_doc(time_s=5 * 3600.0, layer=0.28), report, False, None) == []
    # appearance matters: no coarser layer
    assert fb.build_suggestions(make_doc(time_s=5 * 3600.0), report, True, None) == []


def test_the_thresholds_are_data() -> None:
    t = fb.Thresholds(support_fraction=0.5, long_print_s=10.0)
    assert fb.THRESHOLDS.support_fraction == 0.15 and t.support_fraction == 0.5


def test_the_analysis_own_suggestion_for_a_warning_is_offered_once(tmp_path) -> None:
    report = make_report(tmp_path, brim_warning=True)
    got = fb.build_suggestions(make_doc(), report, False, None)
    brim = next(s for s in got if s.id == "s.brim")
    assert brim.change["also"] == {"brim_width": 5}
    doc = make_doc()
    doc.overrides.update({"brim_type": "outer_only", "brim_width": 5})
    assert not any(s.id == "s.brim" for s in fb.build_suggestions(doc, report, False, None))


@pytest.mark.parametrize(
    ("text", "count", "capped", "expected"),
    [
        ("Böyle bas", 2, False, ("accept", [])),
        ("böyle bas", 2, False, ("accept", [])),
        ("Önerileri uygula: 1, 3", 3, False, ("apply", [1, 3])),
        ("önerileri uygula: 2", 3, False, ("apply", [2])),
        ("Önerileri uygula", 2, False, ("apply", [1, 2])),
        ("Önerileri uygula: 4", 3, False, ("note", [])),
        ("Önerileri uygula: 1", 3, True, ("note", [])),
        ("Durdur", 1, False, ("stop", [])),
        ("daha ince katman olsun", 1, False, ("note", [])),
    ],
)
def test_answers_are_read_exactly(text, count, capped, expected) -> None:
    assert fb.parse_answer(text, count, capped) == expected


# --------------------------------------------------------------------------- the station


@pytest.fixture
def long_print(monkeypatch) -> None:
    """Make the 20-minute test print count as long: the layer suggestion appears."""
    monkeypatch.setattr(fb, "THRESHOLDS", fb.Thresholds(long_print_s=60.0))


def feedback_question(env: Env):
    assert env.rig.run.status.value == "waiting_user", env.rig.run.halted_at
    assert env.rig.run.halted_at is S.FEEDBACK
    return env.rig.latest(S.FEEDBACK).questions[0]


def test_with_nothing_to_suggest_the_station_passes_without_a_question(env: Env) -> None:
    finish(env)
    assert env.rig.run.status.value == "completed"
    gate = env.rig.latest(S.FEEDBACK).gate
    assert gate is not None and gate.checks[0].id == "feedback.suggestions"
    assert "öneri yok" in gate.summary and "Dilimleme sonucu: süre" in gate.summary


def test_the_question_has_numbers_numbered_suggestions_and_three_options(
    env: Env, long_print
) -> None:
    env.to_slice()
    q = feedback_question(env)
    assert q.id.startswith("feedback.r1.")
    assert q.text.startswith("Dilimleme sonucu: süre ")
    assert "dk" in q.text and "filament" in q.text and "destek yok" in q.text
    assert "1. Katman yüksekliğini 0,20 mm yerine 0,28 mm yapın." in q.text
    assert "tahmin" in q.text
    assert q.options == ("Böyle bas", "Önerileri uygula: 1", "Durdur")
    arts = {
        a.meta.get("role")
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.station is S.FEEDBACK
    }
    assert {"feedback", "feedback_md"} <= arts


def test_accepting_lets_the_line_go_on_and_delivery_lists_what_was_declined(
    env: Env, long_print
) -> None:
    env.to_slice()
    q = feedback_question(env)
    env.rig.engine.answer(env.rig.rid, {q.id: "Böyle bas"})
    assert env.rig.run.status.value == "completed"
    delivery = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "delivery"
    )
    data = json.loads(env.rig.store.artifact_path(env.rig.rid, delivery).read_text())
    fbk = data["print"]["feedback"]
    assert fbk["accepted"] == [] and fbk["not_accepted"][0]["id"] == "fb.layer.0.28"
    md = env.rig.store.artifact_path(
        env.rig.rid,
        next(
            a
            for a in env.rig.store.get_artifacts(env.rig.rid).values()
            if a.meta.get("role") == "delivery_md"
        ),
    ).read_text("utf-8")
    assert "Kabul edilmedi: Katman yüksekliğini" in md


def test_applying_a_setting_keeps_the_gate_until_slice_re_ran_and_asks_nothing_twice(
    env: Env, long_print
) -> None:
    env.to_slice()
    q = feedback_question(env)
    env.rig.engine.answer(env.rig.rid, {q.id: "Önerileri uygula: 1"})
    assert env.status(S.FEEDBACK) == "failed"
    gate = env.rig.latest(S.FEEDBACK).gate
    assert gate is not None
    rerun = next(c for c in gate.checks if c.id == "feedback.rerun")
    assert rerun.status is CheckStatus.FAILED and rerun.fix_station is S.SLICE
    assert rerun.waivable is False and "`rerun` gerekiyor" in rerun.message
    assert "Katman yüksekliğini" in rerun.message and "station=slice" in rerun.fix_hint
    decision = next(c for c in gate.checks if c.id == "feedback.decision")
    assert decision.actual["accepted"][0]["change"] == {"key": "layer_height", "value": 0.28}
    # a retry that did not re-run slice finds the suggestion still unapplied
    env.rig.engine.retry(env.rig.rid, S.FEEDBACK)
    assert env.check(S.FEEDBACK, "feedback.rerun").status is CheckStatus.FAILED
    # the re-run applies it: the G-code is cut at 0.28 and the question is not asked again
    env.rig.engine.rerun_from(env.rig.rid, S.SLICE)
    assert env.rig.run.status.value == "completed", env.rig.run.halted_at
    doc = json.loads(
        env.rig.store.artifact_path(
            env.rig.rid,
            next(
                a
                for a in env.rig.store.get_artifacts(env.rig.rid).values()
                if a.meta.get("role") == "slice"
                and a.attempt == len(env.rig.run.station(S.SLICE).attempts)
            ),
        ).read_text()
    )
    assert doc["overrides"]["layer_height"] == 0.28 and doc["layer_height_mm"] == 0.28
    assert "Katman yüksekliğini" in doc["override_reasons"]["layer_height"]
    assert doc["verified"] is True


def test_applying_an_orientation_re_runs_printability_with_that_orientation(
    env: Env, monkeypatch
) -> None:
    flip = Suggestion(
        id="fb.orient.180_0_0",
        kind=SuggestionKind.ORIENTATION,
        title='Parçayı "baş aşağı" yönünde basın',
        why="test",
        change={"rpy_deg": [180.0, 0.0, 0.0], "label": "baş aşağı"},
    )
    monkeypatch.setattr(fb, "build_suggestions", lambda *a, **k: [flip])
    env.to_slice()
    q = feedback_question(env)
    env.rig.engine.answer(env.rig.rid, {q.id: "Önerileri uygula: 1"})
    rerun = env.check(S.FEEDBACK, "feedback.rerun")
    assert rerun.fix_station is S.PRINTABILITY and "station=printability" in rerun.fix_hint
    env.rig.engine.rerun_from(env.rig.rid, S.PRINTABILITY)
    assert env.rig.run.status.value == "completed"
    last = env.analyzer.calls[-1]["orientation"]
    assert last is not None and last.rpy_deg == (180.0, 0.0, 0.0)
    slice_doc = next(
        a
        for a in env.rig.store.get_artifacts(env.rig.rid).values()
        if a.meta.get("role") == "slice" and a.attempt == len(env.rig.run.station(S.SLICE).attempts)
    )
    data = json.loads(env.rig.store.artifact_path(env.rig.rid, slice_doc).read_text())
    assert data["orientation_rpy_deg"] == [180.0, 0.0, 0.0]


def test_accepting_a_design_change_sends_the_run_to_build_with_a_hint_for_the_modeller(
    env: Env, monkeypatch
) -> None:
    design = Suggestion(
        id="fb.design.support",
        kind=SuggestionKind.DESIGN,
        title="Çıkıntıyı destek gerektirmeyecek şekilde değiştirin",
        why="test",
        change={"hint": "Replace the overhang with a 45 degree chamfer.", "station": "build"},
    )
    monkeypatch.setattr(fb, "build_suggestions", lambda *a, **k: [design])
    env.to_slice()
    q = feedback_question(env)
    env.rig.engine.answer(env.rig.rid, {q.id: "Önerileri uygula: 1"})
    rerun = env.check(S.FEEDBACK, "feedback.rerun")
    assert rerun.fix_station is S.BUILD
    assert "Modelleyene yönelik" in rerun.fix_hint and "45 degree chamfer" in rerun.fix_hint
    env.rig.engine.rerun_from(env.rig.rid, S.BUILD)
    env.rig.submit_verdict()
    env.rig.advance()
    assert env.rig.run.status.value == "completed", env.rig.run.halted_at


def test_three_applied_rounds_then_only_print_or_stop(env: Env, monkeypatch) -> None:
    def next_wall(doc, report, appearance, notes, t=None):
        n = int(doc.overrides.get("wall_loops", 2)) + 1
        return [
            Suggestion(
                id=f"fb.wall.{n}",
                kind=SuggestionKind.SETTING,
                title=f"Duvar sayısını {n} yapın",
                why="test",
                change={"key": "wall_loops", "value": n},
            )
        ]

    monkeypatch.setattr(fb, "build_suggestions", next_wall)
    env.to_slice()
    for round_no in (1, 2, 3):
        q = feedback_question(env)
        assert q.id.startswith(f"feedback.r{round_no}.")
        assert q.options[1].startswith("Önerileri uygula")
        env.rig.engine.answer(env.rig.rid, {q.id: "Önerileri uygula: 1"})
        assert env.check(S.FEEDBACK, "feedback.rerun").fix_station is S.SLICE
        env.rig.engine.rerun_from(env.rig.rid, S.SLICE)
    q = feedback_question(env)
    assert q.options == ("Böyle bas", "Durdur")
    assert "Üç geri besleme turu" in q.text
    # "apply" is no longer an answer: it is handed back as the user's own words
    env.rig.engine.answer(env.rig.rid, {q.id: "Önerileri uygula: 1"})
    assert env.check(S.FEEDBACK, "feedback.note").status is CheckStatus.FAILED
    env.rig.engine.retry(env.rig.rid, S.FEEDBACK)
    q = feedback_question(env)
    env.rig.engine.answer(env.rig.rid, {q.id: "Böyle bas"})
    assert env.rig.run.status.value == "completed"


def test_stop_halts_the_line_and_free_text_goes_back_to_the_ai(env: Env, long_print) -> None:
    env.to_slice()
    q = feedback_question(env)
    env.rig.engine.answer(env.rig.rid, {q.id: "Katmanı 0.12 yapsak olmaz mı?"})
    c = env.check(S.FEEDBACK, "feedback.note")
    assert c.status is CheckStatus.FAILED and "0.12" in c.message and c.waivable is False
    assert "line retry" in c.fix_hint
    env.rig.engine.retry(env.rig.rid, S.FEEDBACK)  # asked again, new question
    q2 = feedback_question(env)
    assert q2.id != q.id and q2.id.startswith("feedback.r2.")
    env.rig.engine.answer(env.rig.rid, {q2.id: "Durdur"})
    stopped = env.check(S.FEEDBACK, "feedback.stopped")
    assert stopped.status is CheckStatus.FAILED and stopped.waivable is False
    assert env.rig.run.status.value == "halted" and env.status(S.DELIVER) == "pending"


def test_a_setting_the_slicer_would_refuse_is_never_offered(env: Env, monkeypatch) -> None:
    bad = Suggestion(
        id="fb.layer.9",
        kind=SuggestionKind.SETTING,
        title="Katmanı 9 mm yapın",
        why="test",
        change={"key": "layer_height", "value": 9.0},
    )
    monkeypatch.setattr(fb, "build_suggestions", lambda *a, **k: [bad])
    finish(env)
    assert env.rig.run.status.value == "completed"  # nothing usable was left to ask


def test_a_run_of_another_printer_gets_its_own_suggestions(
    tmp_path, slicer_backend, store, clock, backend, brief, long_print
) -> None:
    """The limit of the layer suggestion comes from the printer's nozzle, not from code."""
    env = Env(tmp_path, slicer_backend, store, clock, backend, brief)
    env.print_store.save_setup(pick_setup(slicer_backend, "creality"))
    env.to_printability()
    env.confirm()
    q = feedback_question(env)
    assert "0,28 mm" in q.text
