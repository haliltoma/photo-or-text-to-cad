"""Persistent manager state with atomic writes: which version is active and why others are not."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .paths import home


def state_path() -> Path:
    return home() / "state.json"


def load() -> dict:
    p = state_path()
    if p.exists():
        return json.loads(p.read_text())
    return {"active": None, "previous": None, "quarantine": {}, "history": []}


def save(state: dict) -> None:
    """Write-then-rename so a crash can never leave a half-written state (or lose `active`)."""
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
    os.replace(tmp, p)


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")
