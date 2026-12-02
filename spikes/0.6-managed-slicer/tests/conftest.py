import os
from pathlib import Path

import pytest

from slicer_manager.paths import PROJECT_ROOT

REAL_HOME = PROJECT_ROOT / "slicers"
# The known-bad version used for the mandatory negative test (installed on this machine).
BAD_APP = Path(os.environ.get("ORCA_BAD_APP") or "/nonexistent/OrcaSlicer-2.4.2.app")


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    """Isolated manager home: state, downloads and installs never touch the real slicers/ dir."""
    h = tmp_path / "slicers"
    h.mkdir()
    monkeypatch.setenv("SLICER_MANAGER_HOME", str(h))
    return h


@pytest.fixture
def new_version():
    """Newest stable version, which verify.sh installed under the real slicers/ dir."""
    from slicer_manager import github
    v = github.latest_stable().version
    d = REAL_HOME / v
    assert (d / "install.json").exists(), f"{v} is not installed: run `slicer_manager install latest`"
    return d
