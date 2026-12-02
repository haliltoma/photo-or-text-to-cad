"""The cadai daemon: HTTP + SSE in front of the line engine (contract: core/API.md)."""

from __future__ import annotations

from cadai_core.daemon._version import __version__
from cadai_core.daemon.app import create_app

__all__ = ["__version__", "create_app"]
