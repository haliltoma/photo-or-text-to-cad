"""Filesystem layout. Everything lives under one home directory.

slicers/
  downloads/<asset>            cached, hash-verified downloads
  checksums.json               trust-on-first-use hashes (assets without a published digest)
  <version>/                   one directory per installed version
    install.json               provenance (asset, sha256, verification mode, signature)
    OrcaSlicer.app | ...       the payload
  state.json                   {active, previous, quarantine, history}
.cache/                        HTTP cache (GitHub API, profile files)
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def home() -> Path:
    return Path(os.environ.get("SLICER_MANAGER_HOME", PROJECT_ROOT / "slicers"))


def cache_dir() -> Path:
    return Path(os.environ.get("SLICER_MANAGER_CACHE", PROJECT_ROOT / ".cache"))


def downloads_dir() -> Path:
    return home() / "downloads"
