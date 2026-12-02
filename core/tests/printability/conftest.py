from __future__ import annotations

from pathlib import Path

import pytest
import trimesh

from cadai_core.printability import analyze

from . import _parts as P


@pytest.fixture
def run(tmp_path: Path):
    """``run(mesh, name=..., **analyze kwargs)``: write the STL, analyse it, return the report."""
    counter = iter(range(10_000))

    def _run(mesh: trimesh.Trimesh, *, setup=None, lim=None, **kw):
        path = P.save(mesh, tmp_path, f"part{next(counter)}")
        return analyze(path, setup or P.setup(), lim or P.limits(), **kw)

    return _run
