"""The folders the user allowed the AI to read inputs from (a setting the app writes).

Kept in ``<data_dir>/allowed_folders.json`` (atomic, owner-only). ``seed`` folders come from the
daemon's command line (tests, a headless setup) and are always allowed; they cannot be removed
through the API. Paths are validated when set (``check_allowed_folder``) and again when used
(``check_input_path`` resolves links), so a folder that became a link to somewhere else
does not widen anything.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from cadai_core.daemon._perms import make_owner_only
from cadai_core.daemon.input_policy import MAX_ALLOWED_FOLDERS, InputRejected, check_allowed_folder

FILE_NAME = "allowed_folders.json"


class AllowedFolders:
    def __init__(self, data_dir: Path, seed: Sequence[Path] = (), home: Path | None = None) -> None:
        self._path = data_dir / FILE_NAME
        self._data_dir, self._home = data_dir, home
        self._seed = tuple(Path(p) for p in seed)
        self._lock = threading.Lock()

    def user_folders(self) -> list[Path]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            items = raw["folders"]
            return [Path(x) for x in items if isinstance(x, str) and os.path.isabs(x)]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def roots(self) -> list[Path]:
        """Everything the AI may read from, besides the user's document folders."""
        return [*self._seed, *self.user_folders()]

    def set(self, folders: Sequence[str]) -> list[Path]:
        """Replace the user's list; every folder is checked, nothing is saved on a bad one."""
        if len(folders) > MAX_ALLOWED_FOLDERS:
            raise InputRejected(
                f"invalid folders: at most {MAX_ALLOWED_FOLDERS} folders",
                "remove folders you no longer need",
            )
        checked = [
            check_allowed_folder(f, data_dir=self._data_dir, home=self._home) for f in folders
        ]
        unique = list(dict.fromkeys(checked))
        body = json.dumps({"folders": [str(p) for p in unique]}, indent=2)
        with self._lock:
            fd, tmp = tempfile.mkstemp(dir=self._data_dir, prefix=".folders.", suffix=".tmp")
            try:
                if hasattr(os, "fchmod"):
                    os.fchmod(fd, 0o600)
                else:
                    make_owner_only(tmp)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(body)
                os.replace(tmp, self._path)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(tmp)
                raise
        return unique
