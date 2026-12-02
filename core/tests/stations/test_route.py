"""ROUTE: records the route of the approved brief and refuses routes this phase cannot walk."""

from __future__ import annotations

import json

import pytest

from cadai_core.brief import DesignBrief
from cadai_core.contracts import (
    ArtifactKind,
    CheckStatus,
    Route,
    RunStatus,
    StationId,
    StationStatus,
)
from cadai_core.stations.analysis import approve_id
from tests.stations._x_fixtures import Rig, derived, edit, plate, png_bytes

S = StationId


@pytest.fixture
def rig(store, clock) -> Rig:
    return Rig(store, clock)


def reach_route(rig: Rig, brief: dict) -> None:
    """Drive the line through intake and analysis (approving the brief)."""
    rig.advance()
    rig.submit_and_advance(brief)
    rig.answer({approve_id(DesignBrief.model_validate(brief)): "Onayla"})
    assert rig.status(S.ANALYSIS) is StationStatus.PASSED


def route_report(rig: Rig) -> dict:
    art = next(
        a
        for a in rig.store.get_artifacts(rig.rid).values()
        if a.station is S.ROUTE and a.kind is ArtifactKind.REPORT
    )
    return json.loads(rig.store.artifact_path(rig.rid, art).read_text())


def test_parametric_brief_passes_and_the_run_records_the_route(rig: Rig) -> None:
    rig.text()
    reach_route(rig, plate())
    run = rig.run
    assert run.station(S.ROUTE).status is StationStatus.PASSED
    assert run.route is Route.PARAMETRIC
    assert run.status is RunStatus.COMPLETED
    checks = rig.checks(S.ROUTE)
    assert checks["route.supported"].status is CheckStatus.PASSED
    assert checks["route.inputs_match"].status is CheckStatus.PASSED


def test_the_report_names_the_route_and_the_reason(rig: Rig) -> None:
    rig.text()
    rig.image()
    reach_route(rig, plate())
    report = route_report(rig)
    assert report["route"] == "parametric" and report["supported"] is True
    assert "parametrik" in report["reason"] and "1 metin" in report["reason"]
    assert "1 görsel" in report["reason"]
    assert report["inputs"] == {"text": 1, "image": 1}


@pytest.mark.parametrize("route", ["image_to_3d", "photogrammetry", "existing_file"])
def test_other_routes_stop_the_line_and_say_when_they_come(rig: Rig, route: str) -> None:
    rig.text()
    rig.image("a.png", png_bytes(400, 300))
    rig.image("b.png", png_bytes(400, 300))
    rig.file("part.stl", b"solid x\nendsolid x\n")
    reach_route(rig, edit(plate(), route=route))
    run = rig.run
    assert run.station(S.ROUTE).status is StationStatus.FAILED
    assert run.status is RunStatus.HALTED
    assert run.route is None  # the engine records a route only when ROUTE passes
    assert route_report(rig)["route"] == route and route_report(rig)["supported"] is False
    check = rig.checks(S.ROUTE)["route.supported"]
    assert check.status is CheckStatus.FAILED and check.required and not check.waivable
    assert "Faz 4" in check.message and route in check.message
    assert check.fix_station is S.ANALYSIS and "parametric" in check.fix_hint
    assert rig.checks(S.ROUTE)["route.inputs_match"].status is CheckStatus.PASSED


def test_a_route_without_the_inputs_it_needs_is_a_second_blocking_check(rig: Rig) -> None:
    rig.text()  # no image at all
    reach_route(rig, edit(plate(), route="image_to_3d"))
    checks = rig.checks(S.ROUTE)
    match = checks["route.inputs_match"]
    assert match.status is CheckStatus.FAILED and match.required and not match.waivable
    assert "görsel" in match.message and match.fix_station is S.ANALYSIS
    assert checks["route.supported"].status is CheckStatus.FAILED


def test_parametric_with_only_a_model_file_is_only_a_warning(store, clock) -> None:
    rig = Rig(store, clock)
    rig.file("part.stl", b"solid x\nendsolid x\n")
    reach_route(rig, derived(plate()))
    check = rig.checks(S.ROUTE)["route.inputs_match"]
    assert check.status is CheckStatus.FAILED and not check.required
    assert rig.status(S.ROUTE) is StationStatus.PASSED


def test_fixing_the_route_in_the_brief_and_rerunning_continues(rig: Rig) -> None:
    rig.text()
    reach_route(rig, edit(plate(), route="photogrammetry"))
    assert rig.status(S.ROUTE) is StationStatus.FAILED
    fixed = plate()
    rig.submit(fixed)
    rig.engine.rerun_from(rig.rid, S.ANALYSIS)
    rig.answer({approve_id(DesignBrief.model_validate(fixed)): "Onayla"})
    assert rig.run.status is RunStatus.COMPLETED and rig.run.route is Route.PARAMETRIC


def test_a_missing_brief_is_a_crash_not_a_silent_pass(store, clock) -> None:
    from cadai_core.line.engine import Engine
    from cadai_core.line.fakes import build_line
    from cadai_core.stations.route import RouteStation

    stations = build_line()
    stations[S.ROUTE] = RouteStation()  # type: ignore[assignment]
    engine = Engine(store, stations, clock=clock)
    rid = engine.create_run(store.create_project("p").id).id
    run = engine.advance(rid)  # fake analysis passes without producing a brief
    latest = run.station(S.ROUTE).latest
    assert run.station(S.ROUTE).status is StationStatus.FAILED
    assert latest.gate is None and "design brief" in latest.error
