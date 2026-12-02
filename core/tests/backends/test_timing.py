"""Timing report only (no performance assertion): run with ``-s`` to see the numbers."""

from __future__ import annotations

import time
from pathlib import Path

from cadai_core.backends.api import RenderRequest
from cadai_core.backends.build123d_backend import Build123dBackend

from . import sources as S


def test_report_typical_build_timing(tmp_path, request):
    backend = Build123dBackend()
    timings: dict[str, float] = {}
    for label in ("first", "second", "third"):
        t0 = time.monotonic()
        r = backend.build(S.L_BRACKET, tmp_path / label)
        timings[f"build_{label}_s"] = time.monotonic() - t0
        assert r.ok, r.error
    step = Path(r.files["step"])
    t0 = time.monotonic()
    backend.measure(step)
    timings["measure_s"] = time.monotonic() - t0
    t0 = time.monotonic()
    backend.render(step, tmp_path / "s.png", RenderRequest())
    timings["render_4views_s"] = time.monotonic() - t0
    for k, v in timings.items():
        request.node.user_properties.append((k, round(v, 2)))
    print("\nTIMINGS", {k: round(v, 2) for k, v in timings.items()})
