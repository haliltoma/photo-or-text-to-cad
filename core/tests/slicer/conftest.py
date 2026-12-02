"""Fixtures. Real-slicer tests share one persistent test home (OrcaSlicer 2.5.3 installed through
the manager, stock profiles of its git tag) so downloads happen once per machine, not per run:

    CADAI_SLICER_TEST_HOME   default ~/.cache/cadai-maker-tests/slicer
    CADAI_SLICER_BAD_APP     an installed OrcaSlicer 2.4.2 for the negative test
                             (no default: the negative test is skipped when unset)
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import trimesh

from cadai_core.slicer import SlicerManager
from cadai_core.slicer.manager import SlicerManagerError
from cadai_core.slicer.profiles import ProfileLibrary

GOOD_VERSION = "2.5.3"
REPO = Path(__file__).resolve().parents[3]
SPIKE_DOWNLOADS = REPO / "spikes" / "0.6-managed-slicer" / "slicers" / "downloads"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow: runs the real slicer (still part of the default run)")


@pytest.fixture(scope="session")
def test_home() -> Path:
    home = Path(
        os.environ.get(
            "CADAI_SLICER_TEST_HOME", Path.home() / ".cache" / "cadai-maker-tests" / "slicer"
        )
    )
    (home / "slicers" / "downloads").mkdir(parents=True, exist_ok=True)
    # reuse the DMG the spike already downloaded instead of fetching 365 MB again
    for dmg in SPIKE_DOWNLOADS.glob(f"*V{GOOD_VERSION}.dmg"):
        link = home / "slicers" / "downloads" / dmg.name
        if not link.exists():
            link.symlink_to(dmg)
    return home


@pytest.fixture(scope="session")
def real_manager(test_home: Path) -> SlicerManager:
    """Manager over the shared home with GOOD_VERSION installed and active."""
    m = SlicerManager(test_home)
    try:
        if not (m.layout.version_dir(GOOD_VERSION) / "install.json").exists():
            m.install(GOOD_VERSION)
        if m.status().active != GOOD_VERSION:
            res = m.activate(GOOD_VERSION)
            assert res.ok, res.reason
        m.library(f"v{GOOD_VERSION}")
    except SlicerManagerError as e:  # no network and nothing cached: the tests cannot run
        pytest.skip(f"gerçek slicer hazırlanamadı: {e}")
    return m


@pytest.fixture(scope="session")
def library(real_manager: SlicerManager) -> ProfileLibrary:
    return real_manager.library(f"v{GOOD_VERSION}")


@pytest.fixture(scope="session")
def backend(real_manager: SlicerManager):
    return real_manager.backend()


@pytest.fixture(scope="session")
def cube_stl(tmp_path_factory: pytest.TempPathFactory) -> Path:
    p = tmp_path_factory.mktemp("models") / "cube.stl"
    trimesh.creation.box((20, 20, 20)).export(p)
    return p
