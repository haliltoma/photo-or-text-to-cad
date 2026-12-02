"""Where everything lives under the app's data folder, and what an installed slicer is.

<home>/
  slicers/orca/<version>/        one directory per managed version
    install.json                 provenance: asset, sha256, how it was verified, binary path
    OrcaSlicer.app | OrcaSlicer/ | squashfs-root/   the payload
  slicers/orca/state.json        active, previous, smoke records, known-bad versions, history
  slicers/downloads/             verified downloads (+ .part files while resuming)
  slicers/.lock                  one install / activation at a time
  profiles/orca/<tag>/           system profile JSON of that git tag (<Vendor>.json + <Vendor>/...)
  user_profiles/orca/{machine,filament,process}/<name>.json
  cache/http/                    GitHub API responses
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

ENGINE = "orca"
HOME_ENV = "CADAI_DATA_DIR"


def default_home() -> Path:
    """The app's per-user data folder (override with ``CADAI_DATA_DIR``)."""
    env = os.environ.get(HOME_ENV)
    if env:
        return Path(env).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "cadai-maker"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "cadai-maker"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "cadai-maker"


@dataclass(frozen=True)
class Layout:
    home: Path

    @property
    def slicers(self) -> Path:
        return self.home / "slicers"

    @property
    def engine_dir(self) -> Path:
        return self.slicers / ENGINE

    @property
    def downloads(self) -> Path:
        return self.slicers / "downloads"

    @property
    def state_file(self) -> Path:
        return self.engine_dir / "state.json"

    @property
    def lock_file(self) -> Path:
        return self.slicers / ".lock"

    @property
    def profiles(self) -> Path:
        return self.home / "profiles" / ENGINE

    @property
    def user_profiles(self) -> Path:
        return self.home / "user_profiles" / ENGINE

    @property
    def cache(self) -> Path:
        return self.home / "cache"

    def version_dir(self, version: str) -> Path:
        return self.engine_dir / version


@dataclass(frozen=True)
class SlicerInstall:
    """A slicer binary the backend can run: managed (we downloaded it) or external."""

    version: str
    binary: Path
    root: Path
    kind: str = "managed"  # "managed" | "external"
    #: git tag whose system profiles pair with this binary (e.g. "v2.5.3").
    profile_tag: str | None = None
