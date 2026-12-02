"""The package version (its own module so that ``daemon.app`` need not import the package)."""

from __future__ import annotations

from importlib import metadata

try:
    __version__ = metadata.version("cadai-core")
except metadata.PackageNotFoundError:  # pragma: no cover - running from a bare checkout
    __version__ = "0.0.0"
