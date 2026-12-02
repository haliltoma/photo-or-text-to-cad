"""Contract invariants: these are the rules the rest of the system relies on."""

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from cadai_core.contracts import (
    STATION_ORDER,
    Artifact,
    ArtifactKind,
    Check,
    CheckStatus,
    GateResult,
    GateStatus,
    Question,
    Run,
    StationId,
    StationOutcome,
    StationState,
    StationStatus,
    new_run_stations,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def check(i: int, status: CheckStatus, required: bool = True) -> Check:
    msg = None if status is CheckStatus.PASSED else "why"
    return Check(id=f"c{i}", label=f"c{i}", status=status, required=required, message=msg)


def test_eleven_stations_in_prd_order():
    assert [s.value for s in STATION_ORDER] == [
        "intake", "analysis", "route", "build", "numeric_verify", "visual_verify",
        "mesh_prep", "printability", "slice", "feedback", "deliver",
    ]  # fmt: skip


@given(
    st.lists(
        st.tuples(st.sampled_from(list(CheckStatus)), st.booleans()), min_size=0, max_size=12
    )
)
def test_gate_passes_iff_every_required_check_passed(specs):
    checks = tuple(check(i, s, r) for i, (s, r) in enumerate(specs))
    gate = GateResult(checks=checks, summary="s")
    expected = all(s is CheckStatus.PASSED for s, r in specs if r)
    assert gate.passed is expected
    assert (gate.status is GateStatus.PASSED) is expected


def test_required_not_checked_blocks_the_gate():
    gate = GateResult(checks=(check(0, CheckStatus.NOT_CHECKED),), summary="s")
    assert not gate.passed
    assert [c.id for c in gate.blocking] == ["c0"]


def test_optional_not_checked_does_not_block():
    gate = GateResult(checks=(check(0, CheckStatus.NOT_CHECKED, required=False),), summary="s")
    assert gate.passed


@pytest.mark.parametrize("status", [CheckStatus.FAILED, CheckStatus.NOT_CHECKED])
def test_non_passing_check_must_explain_itself(status):
    with pytest.raises(ValidationError):
        Check(id="x", label="x", status=status)


def test_duplicate_check_ids_rejected():
    with pytest.raises(ValidationError):
        GateResult(checks=(check(0, CheckStatus.PASSED), check(0, CheckStatus.PASSED)), summary="s")


def test_outcome_needs_exactly_one_kind():
    gate = GateResult(checks=(), summary="s")
    q = (Question(id="q", text="?"),)
    StationOutcome(gate=gate)
    StationOutcome(questions=q)
    StationOutcome(skipped_reason="not this route")
    with pytest.raises(ValidationError):
        StationOutcome()
    with pytest.raises(ValidationError):
        StationOutcome(gate=gate, questions=q)
    with pytest.raises(ValidationError):
        StationOutcome(gate=gate, skipped_reason="x")


@pytest.mark.parametrize("bad", ["/abs/x.stl", "../x.stl", "a/../../x.stl", "C:/x.stl", "\\x.stl"])
def test_artifact_path_must_stay_inside_run_dir(bad):
    with pytest.raises(ValidationError):
        Artifact(
            id="a", kind=ArtifactKind.STL, path=bad, sha256="0" * 64, size_bytes=1,
            station=StationId.BUILD, attempt=1,
        )  # fmt: skip


def test_run_requires_all_stations_in_order():
    Run(id="r", project_id="p", created_at=NOW, stations=new_run_stations())
    with pytest.raises(ValidationError):
        Run(id="r", project_id="p", created_at=NOW, stations=new_run_stations()[:-1])
    with pytest.raises(ValidationError):
        Run(id="r", project_id="p", created_at=NOW, stations=tuple(reversed(new_run_stations())))


def test_halted_at_reports_first_blocking_station():
    stations = list(new_run_stations())
    stations[0] = StationState(id=StationId.INTAKE, status=StationStatus.PASSED)
    stations[1] = StationState(id=StationId.ANALYSIS, status=StationStatus.WAITING_USER)
    run = Run(id="r", project_id="p", created_at=NOW, stations=tuple(stations))
    assert run.halted_at is StationId.ANALYSIS
    assert Run(id="r", project_id="p", created_at=NOW, stations=new_run_stations()).halted_at is None


def test_models_are_immutable():
    run = Run(id="r", project_id="p", created_at=NOW, stations=new_run_stations())
    with pytest.raises(ValidationError):
        run.revision = 5
