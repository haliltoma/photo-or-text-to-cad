"""The real line end to end: text in, verified files out. Engine level, real backend.

Every scenario runs twice: with minimal stand-ins for stations 1 to 3 (always available) and
with the real INTAKE / ANALYSIS / ROUTE stations of the other agent (skipped while those
modules do not import). The protocol-level run (daemon + MCP over stdio) is in
tests/mcp/test_real_flow.py.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
import trimesh

from cadai_core.contracts import ArtifactKind, RunStatus, StationId, StationStatus

from ._y_support import GOLDEN, GOLDEN_VOLUME, SHIFTED, Rig

S = StationId
V = S.VISUAL_VERIFY


def real_front_available() -> bool:
    try:
        for module, cls in (
            ("intake", "IntakeStation"),
            ("analysis", "AnalysisStation"),
            ("route", "RouteStation"),
        ):
            getattr(importlib.import_module(f"cadai_core.stations.{module}"), cls)
    except (ImportError, AttributeError):
        return False
    return True


FRONTS = [
    pytest.param(False, id="stand-ins"),
    pytest.param(
        True,
        id="real-front",
        marks=pytest.mark.skipif(
            not real_front_available(), reason="stations 1-3 are not importable yet"
        ),
    ),
]


@pytest.fixture(params=FRONTS)
def line(request, store, clock, backend, brief) -> Rig:
    r = Rig(store, clock, backend, require_approval=True, real_front=request.param)
    r.start(brief)
    return r


def delivered_stl(rig: Rig) -> trimesh.Trimesh:
    return trimesh.load(rig.store.run_dir(rig.rid) / "deliverables" / "l_braket.stl")


def test_text_to_delivered_stl_with_the_expected_volume(line: Rig) -> None:
    run = line.drive_to_visual()
    assert run.status is RunStatus.WAITING_AGENT and run.halted_at is V
    assert [line.status(s) for s in list(StationId)[:5]] == ["passed"] * 5
    line.submit_verdict()
    run = line.advance()
    assert run.status is RunStatus.COMPLETED, (run.halted_at, line.latest(run.halted_at).gate)

    statuses = {s.id.value: s.status for s in run.stations}
    assert (
        statuses["mesh_prep"] is StationStatus.SKIPPED
        and statuses["slice"] is StationStatus.SKIPPED
    )
    assert statuses["deliver"] is StationStatus.PASSED

    mesh = delivered_stl(line)
    expected = line.brief.expectations.volume_mm3
    assert mesh.is_watertight
    print(f"\ndelivered STL volume {mesh.volume:.2f} mm3, brief expects {expected:.2f} mm3")
    assert mesh.volume == pytest.approx(expected, rel=0.01)
    assert mesh.volume == pytest.approx(GOLDEN_VOLUME, rel=0.01)
    assert mesh.extents == pytest.approx([40, 30, 40], abs=0.05)


def test_a_hole_2_6_mm_off_stops_at_numeric_and_a_corrected_source_completes(line: Rig) -> None:
    line.drive_to_visual(SHIFTED)
    run = line.run
    assert run.status is RunStatus.HALTED and run.halted_at is S.NUMERIC_VERIFY
    blocking = line.latest(S.NUMERIC_VERIFY).gate.blocking
    assert blocking and all(c.fix_station is S.BUILD for c in blocking)
    assert any("2,60 mm" in (c.message or "") for c in blocking)
    front_before = {sid: line.run.station(sid) for sid in (S.INTAKE, S.ANALYSIS, S.ROUTE)}

    line.submit_source(GOLDEN)
    run = line.engine.rerun_from(line.rid, S.BUILD)
    assert run.status is RunStatus.WAITING_AGENT and run.halted_at is V
    line.submit_verdict()
    run = line.advance()
    assert run.status is RunStatus.COMPLETED

    for sid, before in front_before.items():  # the evidence of stations 1-3 was never touched
        assert run.station(sid) == before, sid
    build = run.station(S.BUILD)
    assert build.attempts[-1].current and not any(a.current for a in build.attempts[:-1])
    assert len(build.attempts) >= 2
    numeric = run.station(S.NUMERIC_VERIFY)
    assert numeric.attempts[0].status is StationStatus.FAILED and not numeric.attempts[0].current
    assert numeric.latest.status is StationStatus.PASSED
    assert delivered_stl(line).volume == pytest.approx(GOLDEN_VOLUME, rel=0.01)


def test_the_delivered_stl_is_the_one_numeric_verification_measured(line: Rig) -> None:
    line.drive_to_visual()
    line.submit_verdict()
    line.advance()
    numeric = next(
        a
        for a in line.artifacts(ArtifactKind.REPORT, S.NUMERIC_VERIFY)
        if a.meta.get("role") == "numeric"
    )
    stl = Path(line.store.run_dir(line.rid) / "deliverables" / "l_braket.stl")
    import hashlib

    assert numeric.meta["stl_sha256"] == hashlib.sha256(stl.read_bytes()).hexdigest()
    assert line.checks(S.DELIVER)["deliver.traceable"].status.value == "passed"


def test_the_ai_cannot_skip_the_visual_check_by_staying_silent(line: Rig) -> None:
    line.drive_to_visual()
    run = line.advance()  # advancing without a verdict only asks again
    assert run.status is RunStatus.WAITING_AGENT and run.halted_at is V
    assert line.status(S.DELIVER) == "pending"
    line.submit_verdict(skip=("shape",))
    run = line.advance()
    assert run.status is RunStatus.HALTED and line.status(S.DELIVER) == "pending"
