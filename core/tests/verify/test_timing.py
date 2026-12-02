"""verify_numeric speed on a typical part (mesh loading included). Run with -s to see it."""

from __future__ import annotations

import statistics
import time

from cadai_core.verify import verify_numeric

from .conftest import make_brief
from .families import FAMILIES


def test_verify_numeric_runs_under_one_second(models, request):
    fam = FAMILIES["plate"]
    built = models.family(fam)
    brief = make_brief(fam, built)
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        gate = verify_numeric(brief, built.result.measurements, built.result.features, built.stl)
        times.append(time.perf_counter() - t0)
    assert gate.passed
    med = statistics.median(times)
    request.node.user_properties.append(("verify_numeric_median_s", round(med, 3)))
    print(
        f"\nTIMING verify_numeric median {med:.3f}s max {max(times):.3f}s ({len(gate.checks)} checks)"
    )
    assert med < 1.0
