"""The cadai daemon: HTTP + SSE in front of the line engine (contract: core/API.md)."""

from __future__ import annotations

from importlib import metadata

try:
    __version__ = metadata.version("cadai-core")
except metadata.PackageNotFoundError:  # pragma: no cover - running from a bare checkout
    __version__ = "0.0.0"

from cadai_core.daemon.app import create_app

__all__ = ["__version__", "create_app"]
