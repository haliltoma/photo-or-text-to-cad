"""BUILD station: every branch, with the real build123d backend (sandbox included)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.backends.sandbox import WeakSandbox
from cadai_core.contracts import ArtifactKind, CheckStatus, StationId, StationStatus
from cadai_core.stations.build import BuildStation

from ._y_support import GOLDEN, GOLDEN_VOLUME, Rig

S = StationId
pytestmark = pytest.mark.filterwarnings("ignore")


def run_build(rig: Rig, source: str | None = None) -> None:
    if source is not None:
        rig.submit_source(source)
    rig.advance()


def test_asks_for_the_source_with_the_brief_numbers_in_a_short_request(rig: Rig) -> None:
    run = rig.advance()
    assert run.status.value == "waiting_agent" and run.halted_at is S.BUILD
    work = rig.latest(S.BUILD).work[0]
    assert work.id == "model_source" and work.kind.value == "model_source"
    text = work.instructions
    assert len(text) <= 1200
    brief_art = rig.artifacts(ArtifactKind.DESIGN_BRIEF)[0]
    assert brief_art.id in text and rig.rid in text
    for name, value in (("base", 40), ("depth", 30), ("height", 40), ("t", 3), ("hole_d", 5)):
        assert f"{name}={value}" in text
    assert "base on Z=0" in text  # the placement sentence
    assert "topic:'model_source'" in text and "RAW Python" in text


def test_a_long_parameter_list_is_shortened_to_fit(rig: Rig, brief) -> None:
    from cadai_core.brief import Dim, Parameter, Source

    many = brief.model_copy(
        update={
            "parameters": tuple(
                Parameter(
                    name=f"parameter_{i}", label="p", dim=Dim(value=i + 0.5, source=Source.USER)
                )
                for i in range(80)
            )
        }
    )
    rig.start(many)  # a second brief: the latest wins
    rig.advance()
    assert len(rig.latest(S.BUILD).work[0].instructions) <= 1200


def test_a_valid_source_passes_and_publishes_everything_later_stations_read(rig: Rig) -> None:
    run_build(rig, GOLDEN)
    assert rig.status(S.BUILD) == "passed", rig.latest(S.BUILD)
    checks = rig.checks(S.BUILD)
    assert set(checks) == {
        "build.sandbox",
        "build.ok",
        "build.solids",
        "build.mesh",
        "build.mesh.clean",
    }
    # limited mode (Windows CI) reports build.sandbox as a visible, non-required warning
    assert all(
        c.status is CheckStatus.PASSED
        for c in checks.values()
        if not (c.id == "build.sandbox" and not c.required)
    )
    kinds = {a.kind for a in (rig.store.get_artifacts(rig.rid).values()) if a.station is S.BUILD}
    assert {
        ArtifactKind.CAD_SOURCE,
        ArtifactKind.STEP,
        ArtifactKind.STL,
        ArtifactKind.GLB,
        ArtifactKind.REPORT,
    } <= kinds
    import json

    geometry = next(
        a for a in rig.artifacts(ArtifactKind.REPORT, S.BUILD) if a.meta.get("role") == "geometry"
    )
    data = json.loads(rig.read(geometry))
    assert data["measurements"]["volume_mm3"] == pytest.approx(GOLDEN_VOLUME, rel=1e-3)
    assert sum(f["kind"] == "cylinder_hole" for f in data["features"]) == 2
    assert data["params"]["hole_d"] == 5.0
    source = rig.artifacts(ArtifactKind.CAD_SOURCE, S.BUILD)[0]
    assert rig.read(source) == GOLDEN


def test_a_syntax_error_names_the_line_and_keeps_the_backend_text(rig: Rig) -> None:
    broken = 'from build123d import *\nPARAMS = {"base": 1}\nresult = Box(1, 2 3)\n'
    run_build(rig, broken)
    assert rig.status(S.BUILD) == "failed"
    ok = rig.checks(S.BUILD)["build.ok"]
    assert ok.status is CheckStatus.FAILED and ok.fix_station is S.BUILD and not ok.waivable
    assert "satır 3" in ok.message and "SyntaxError" in ok.message
    assert "satırındaki hatayı düzeltin" in ok.fix_hint and "rerun station=build" in ok.fix_hint
    assert set(rig.checks(S.BUILD)) == {"build.sandbox", "build.ok"}  # nothing was measured
    assert rig.latest(S.BUILD).gate.blocking[0].id == "build.ok"
    # the failing source stays visible as evidence
    assert rig.artifacts(ArtifactKind.CAD_SOURCE, S.BUILD)


def test_a_param_missing_from_params_is_named_before_anything_runs(rig: Rig, backend) -> None:
    source = GOLDEN.replace('"hole_d": 5.0', '"hole": 5.0')
    before = backend.build_calls
    run_build(rig, source)
    assert rig.status(S.BUILD) == "failed"
    checks = rig.checks(S.BUILD)
    assert list(checks) == ["build.params"]
    check = checks["build.params"]
    assert "hole_d" in check.message and check.fix_station is S.BUILD and not check.waivable
    assert "hole_d=5" in check.fix_hint
    assert backend.build_calls == before  # the sandbox was never started


def test_params_that_is_not_a_literal_is_reported(rig: Rig) -> None:
    source = GOLDEN.replace(
        'PARAMS = {"base": 40.0,', 'PARAMS = dict(base=40.0) if 1 else {"base": 40.0,'
    )
    run_build(rig, source.replace('"hole_d": 5.0}', '"hole_d": 5.0}', 1))
    assert rig.status(S.BUILD) == "failed"
    assert "build.params" in rig.checks(S.BUILD)


def test_a_script_without_result_fails_with_the_backend_error(rig: Rig) -> None:
    source = GOLDEN.replace("result = part", "shape = part")
    run_build(rig, source)
    ok = rig.checks(S.BUILD)["build.ok"]
    assert ok.status is CheckStatus.FAILED and "result" in ok.message
    assert ok.fix_hint and "guide" in ok.fix_hint


def test_a_runtime_error_gives_the_traceback_line(rig: Rig) -> None:
    source = GOLDEN.replace("result = part", "x = 1 / 0\nresult = part")
    run_build(rig, source)
    ok = rig.checks(S.BUILD)["build.ok"]
    assert "ZeroDivisionError" in ok.message and "satır" in ok.message


def test_the_wrong_number_of_bodies_fails_solids(rig: Rig) -> None:
    source = GOLDEN.replace("result = part", "result = part + Pos(100, 0, 0) * Box(5, 5, 5)")
    run_build(rig, source)
    assert rig.status(S.BUILD) == "failed"
    solids = rig.checks(S.BUILD)["build.solids"]
    assert solids.status is CheckStatus.FAILED and solids.expected == 1 and solids.actual == 2
    assert "ayrı gövde" in solids.fix_hint and solids.fix_station is S.BUILD
    assert rig.checks(S.BUILD)["build.ok"].status is CheckStatus.PASSED


def test_the_station_stops_the_line_and_a_corrected_source_rerun_passes(rig: Rig) -> None:
    run_build(rig, "from build123d import *\nPARAMS = {}\nresult = 3 +\n")
    assert rig.run.status.value == "halted"
    rig.submit_source(GOLDEN)
    run = rig.engine.rerun_from(rig.rid, S.BUILD)
    assert run.station(S.BUILD).status is StationStatus.PASSED
    assert len(run.station(S.BUILD).attempts) >= 2
    assert [a.current for a in run.station(S.BUILD).attempts][-1] is True


def test_a_timeout_fails_cleanly(store, clock, backend, brief) -> None:
    rig = Rig(store, clock, Build123dBackend(), timeout_s=6.0)
    rig.start(brief)
    run_build(rig, GOLDEN.replace("result = part", "while True:\n    pass"))
    assert rig.status(S.BUILD) == "failed"
    ok = rig.checks(S.BUILD)["build.ok"]
    assert "timed out" in ok.message and "zaman sınırını aştı" in ok.fix_hint
    assert rig.latest(S.BUILD).error is None  # a gate failure, not a crash


def test_a_source_that_tries_to_escape_is_blocked_and_the_station_survives(
    store, clock, brief, tmp_path: Path
) -> None:
    backend = Build123dBackend()
    if backend.sandbox is None or backend.sandbox.mode.value == "weak":
        pytest.skip("limited mode runs model code without file isolation, by design")
    rig = Rig(store, clock, backend)
    rig.start(brief)
    victim = tmp_path / "escaped.txt"
    run_build(rig, f'open({str(victim)!r}, "w").write("x")\n' + GOLDEN)
    assert not victim.exists()
    assert rig.status(S.BUILD) == "failed"
    ok = rig.checks(S.BUILD)["build.ok"]
    assert ok.status is CheckStatus.FAILED and "rror" in ok.message
    assert rig.latest(S.BUILD).error is None


def test_a_weak_sandbox_fails_build_sandbox_and_is_not_waivable(store, clock, brief) -> None:
    weak = Build123dBackend(
        sandbox=WeakSandbox("test control"), allow_weak_sandbox=True, sandbox_policy="strong_only"
    )
    rig = Rig(store, clock, weak)
    rig.start(brief)
    run_build(rig, GOLDEN)
    assert rig.status(S.BUILD) == "failed"
    sandbox = rig.checks(S.BUILD)["build.sandbox"]
    assert sandbox.status is CheckStatus.FAILED and not sandbox.waivable
    assert sandbox.fix_station is S.BUILD and "weak" in sandbox.message
    assert rig.checks(S.BUILD)["build.ok"].status is CheckStatus.PASSED


def test_no_sandbox_at_all_fails_both_checks_and_runs_nothing(
    store, clock, brief, tmp_path
) -> None:
    class NoSandbox(Build123dBackend):
        def __init__(self) -> None:
            super().__init__()
            self.sandbox = None
            self.unavailable_reason = "no sandbox here"

    rig = Rig(store, clock, NoSandbox())
    rig.start(brief)
    run_build(rig, GOLDEN)
    checks = rig.checks(S.BUILD)
    assert checks["build.sandbox"].status is CheckStatus.FAILED
    assert checks["build.ok"].status is CheckStatus.FAILED
    assert "no sandbox here" in checks["build.ok"].message


def test_a_missing_mesh_file_fails_build_mesh(store, clock, brief, backend) -> None:
    class NoGlb:
        name = "x"
        sandbox = backend.sandbox

        def build(self, *a, **kw):
            r = backend.build(*a, **kw)
            Path(r.files.pop("glb")).unlink()
            return r

    rig = Rig(store, clock, NoGlb())  # type: ignore[arg-type]
    rig.start(brief)
    run_build(rig, GOLDEN)
    mesh = rig.checks(S.BUILD)["build.mesh"]
    assert mesh.status is CheckStatus.FAILED and "glb" in mesh.message


def test_a_backend_exception_is_a_crashed_attempt_not_a_gate_failure(store, clock, brief) -> None:
    class Broken:
        name = "x"

        def build(self, *a, **kw):
            raise RuntimeError("sandbox could not start")

    rig = Rig(store, clock, Broken())  # type: ignore[arg-type]
    rig.start(brief)
    rig.submit_source(GOLDEN)
    rig.advance()
    latest = rig.latest(S.BUILD)
    assert latest.error and "sandbox could not start" in latest.error and latest.gate is None


def test_bad_constructor_arguments_are_refused(backend) -> None:
    with pytest.raises(ValueError):
        BuildStation(backend, timeout_s=0)


def test_limited_mode_chosen_by_the_user_is_accepted_with_a_visible_warning(
    store, clock, brief
) -> None:
    from cadai_core.backends.sandbox import LIMITED_WARNING_TR

    limited = Build123dBackend(sandbox=WeakSandbox("test"), sandbox_policy="allow_limited")
    rig = Rig(store, clock, limited)
    rig.start(brief)
    run_build(rig, GOLDEN)
    assert rig.status(S.BUILD) == "passed"
    check = rig.checks(S.BUILD)["build.sandbox"]
    assert check.status is CheckStatus.NOT_CHECKED and not check.required
    assert check.message == LIMITED_WARNING_TR and check.actual == "weak"


def test_the_policy_decides_per_call_and_the_default_is_strong_only(tmp_path) -> None:
    from cadai_core.backends import sandbox as sbmod

    backend = Build123dBackend(sandbox=WeakSandbox("test"))
    before = sbmod.get_sandbox_policy()
    sbmod.set_sandbox_policy("strong_only")
    src = "from build123d import *\nresult = Box(1, 1, 1)\n"
    try:
        assert backend.sandbox is None and "NOT run" in (backend.unavailable_reason or "")
        assert not backend.build(src, tmp_path / "a").ok
        sbmod.set_sandbox_policy("allow_limited")  # the user's switch, no new backend needed
        assert backend.sandbox is not None
        assert backend.build(src, tmp_path / "b").ok
    finally:
        sbmod.set_sandbox_policy(before)
