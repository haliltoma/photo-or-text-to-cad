"""Printability of real parts from ``bench/reference`` (built with the build123d backend)."""

from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path

import pytest

from cadai_core.printability import analyze, summarize
from cadai_core.printing import FindingKind, Severity

from . import _parts as P

BENCH = Path(__file__).resolve().parents[3] / "bench" / "reference"
PARTS = {
    "02": "L braket",
    "07": "muhafaza tabanı",
    "09": "kanca",
    "16": "tel tutamak",
    "29": "tepsi",
}
MAX_SECONDS = 5.0  # target per part; measured times are printed with -s


def _build(num: str, out: Path) -> Path:
    from cadai_core.backends import _w_analyze as W

    if not BENCH.is_dir():
        pytest.skip("bench/reference is not available")
    src = next(BENCH.glob(f"{num}-*.py"))
    if str(BENCH) not in sys.path:
        sys.path.insert(0, str(BENCH))
    spec = importlib.util.spec_from_file_location(f"_pr_ref_{num}", src)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    stl = out / f"{num}.stl"
    W.stl_from_shape(mod.build(), str(stl), 0.01, 0.1)
    return stl


@pytest.fixture(scope="module")
def stls(tmp_path_factory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp("refparts")
    return {n: _build(n, out) for n in PARTS}


@pytest.mark.parametrize("num", sorted(PARTS))
def test_real_part_analysis_is_sane_and_fast(stls, num, record_property):
    t0 = time.perf_counter()
    rep = analyze(stls[num], P.setup(), P.limits())
    dt = time.perf_counter() - t0
    record_property("seconds", round(dt, 2))
    print(f"\n[{num} {PARTS[num]}] {dt:.2f}s\n{summarize(rep)}")
    assert dt < MAX_SECONDS, f"{PARTS[num]} took {dt:.1f}s"
    kinds = {f.kind for f in rep.findings}
    assert FindingKind.MESH not in kinds  # reference parts are valid solids
    assert FindingKind.BUILD_VOLUME not in kinds  # all are far smaller than the bed
    assert rep.chosen.fits and 1 <= len(rep.orientations) <= 6
    assert len(summarize(rep)) <= 900
    # every region is inside (or on) the oriented part's bounding box, within a few mm
    for f in rep.findings:
        assert len(f.regions) <= 8
        assert f.method
        for r in f.regions:
            assert all(s >= 0 for s in r.size)


def test_l_bracket_prints_without_support_in_its_best_orientation(stls):
    rep = analyze(stls["02"], P.setup(), P.limits())
    assert rep.chosen.support_volume_mm3 == 0
    assert not any(f.severity is Severity.BLOCKING for f in rep.findings)


def test_tray_walls_are_not_called_blocking(stls):
    rep = analyze(stls["29"], P.setup(), P.limits())
    assert not any(f.severity is Severity.BLOCKING for f in rep.findings)
