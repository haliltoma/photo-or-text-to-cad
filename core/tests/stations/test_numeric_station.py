"""NUMERIC_VERIFY station: the gate is verify_numeric's, unchanged, and the evidence is kept."""

from __future__ import annotations

import json

import pytest

from cadai_core.contracts import ArtifactKind, CheckStatus, StationId
from cadai_core.verify import verify_numeric

from ._y_support import GOLDEN, SHIFTED, Rig

S = StationId


def to_numeric(rig: Rig, source: str) -> None:
    rig.submit_source(source)
    rig.advance()


def test_a_correct_model_passes_and_the_report_lists_every_check(rig: Rig) -> None:
    to_numeric(rig, GOLDEN)
    assert rig.status(S.NUMERIC_VERIFY) == "passed", rig.latest(S.NUMERIC_VERIFY).gate
    report = next(
        a
        for a in rig.artifacts(ArtifactKind.REPORT, S.NUMERIC_VERIFY)
        if a.meta.get("role") == "numeric"
    )
    data = json.loads(rig.read(report))
    gate = rig.latest(S.NUMERIC_VERIFY).gate
    assert [c["id"] for c in data["checks"]] == [c.id for c in gate.checks]
    assert data["status"] == "passed" and data["summary"] == gate.summary
    stl = next(a for a in rig.artifacts(ArtifactKind.STL, S.BUILD))
    assert data["stl_sha256"] == stl.sha256 == report.meta["stl_sha256"]
    assert {"solids", "volume"} <= {c.id for c in gate.checks}


def test_the_gate_is_exactly_what_verify_numeric_returns(rig: Rig, backend) -> None:
    to_numeric(rig, GOLDEN)
    stl = rig.artifacts(ArtifactKind.STL, S.BUILD)[0]
    built = backend.build(GOLDEN, rig.store.run_dir(rig.rid) / "again", params=None)
    expected = verify_numeric(
        rig.brief, built.measurements, built.features, rig.store.artifact_path(rig.rid, stl)
    )
    assert rig.latest(S.NUMERIC_VERIFY).gate == expected


def test_a_hole_2_6_mm_off_fails_and_the_fix_belongs_to_build(rig: Rig) -> None:
    to_numeric(rig, SHIFTED)
    assert rig.status(S.BUILD) == "passed"  # the build itself is fine
    assert rig.status(S.NUMERIC_VERIFY) == "failed"
    gate = rig.latest(S.NUMERIC_VERIFY).gate
    blocking = gate.blocking
    assert blocking and all(c.fix_station is S.BUILD for c in blocking)
    assert any("2,60" in (c.message or "") for c in blocking)
    assert not any(c.waivable for c in blocking)
    assert rig.run.status.value == "halted" and rig.run.halted_at is S.NUMERIC_VERIFY
    assert rig.status(S.VISUAL_VERIFY) == "pending"  # nothing downstream ran


def test_a_model_of_the_wrong_size_fails_with_a_hint(rig: Rig) -> None:
    taller = GOLDEN.replace('P["height"], align', 'P["height"] + 6, align')
    assert taller != GOLDEN
    to_numeric(rig, taller)
    gate = rig.latest(S.NUMERIC_VERIFY).gate
    assert not gate.passed
    assert all(c.status is not CheckStatus.PASSED and c.fix_hint for c in gate.blocking)
    assert any(c.id.startswith("size") or c.id == "volume" for c in gate.blocking)


def test_the_station_needs_the_build_artifacts(store, clock, backend, brief) -> None:
    from cadai_core.stations._brief_io import UpstreamError  # noqa: F401
    from cadai_core.stations.numeric import NumericVerifyStation

    class Ctx:
        def artifacts(self, *a, **kw):
            return ()

    with pytest.raises(Exception, match="design brief"):
        NumericVerifyStation().run(Ctx())  # type: ignore[arg-type]
