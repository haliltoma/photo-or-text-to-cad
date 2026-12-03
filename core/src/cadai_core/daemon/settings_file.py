"""The few settings the user's app changes and that must survive a daemon restart.

``<data dir>/settings.json``, written atomically and owner-only where the platform has file
modes (on Windows the file lives under the user's profile, whose ACL already limits it to the
user; no extra ACL is set). A missing or damaged file means defaults: never an error, and
never a weaker sandbox than the safe default.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

SETTINGS_NAME = "settings.json"
_ALLOWED = {"sandbox_policy": ("strong_only", "allow_limited")}


def load_settings(data_dir: Path) -> dict[str, Any]:
    try:
        raw = json.loads((Path(data_dir) / SETTINGS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if k in _ALLOWED and v in _ALLOWED[k]}


def save_settings(data_dir: Path, changes: dict[str, Any]) -> None:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    doc = {**load_settings(data_dir), **changes}
    fd, tmp = tempfile.mkstemp(dir=data_dir, prefix=".settings.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        os.replace(tmp, data_dir / SETTINGS_NAME)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
