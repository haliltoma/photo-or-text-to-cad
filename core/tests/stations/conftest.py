"""Fixtures of the BUILD..DELIVER station tests (the real backend, cached across the session)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cadai_core.backends.api import BuildResult
from cadai_core.backends.build123d_backend import Build123dBackend
from cadai_core.brief import DesignBrief

from ._y_support import GOLDEN, GOLDEN_PARAMS, CachedBackend, Rig, make_brief


@pytest.fixture(scope="session")
def real_backend() -> Build123dBackend:
    return Build123dBackend()


@pytest.fixture(scope="session")
def backend(real_backend: Build123dBackend, tmp_path_factory) -> CachedBackend:
    return CachedBackend(real_backend, tmp_path_factory.mktemp("station-cache"))


@pytest.fixture(scope="session")
def golden_build(backend: CachedBackend, tmp_path_factory) -> BuildResult:
    out = tmp_path_factory.mktemp("golden")
    result = backend.build(GOLDEN, out, params=GOLDEN_PARAMS)
    assert result.ok, result.error
    return result


@pytest.fixture(scope="session")
def brief(golden_build: BuildResult) -> DesignBrief:
    return make_brief(golden_build, Path(golden_build.files["stl"]))


@pytest.fixture
def rig(store, clock, backend, brief) -> Rig:
    r = Rig(store, clock, backend)
    r.start(brief)
    return r


# --------------------------------------------------------------------------- the print stations

from tests.slicer.conftest import real_manager, test_home  # noqa: F401  (shared slicer home)


@pytest.fixture(scope="session")
def slicer_backend(real_manager):  # noqa: F811
    """The REAL OrcaSlicer backend of the shared test home (skips when it cannot be had)."""
    return real_manager.backend()


@pytest.fixture
def env(tmp_path, slicer_backend, store, clock, backend, brief):
    from ._print_env import Env

    return Env(tmp_path, slicer_backend, store, clock, backend, brief)
