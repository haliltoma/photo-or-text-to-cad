"""Where the print setup and the user's calibrations live on disk.

``<data>/print/setup.json``                    the app-wide "last used / default" ``PrintSetup``
``<data>/print/calibration/<key>.json``        one ``Calibration`` per (machine, filament)

The default setup is a proposal until a person confirms it: the AI side can only ever write
``confirmed=false`` (MCP ``print_setup propose``); the confirmed flag is written by the app
(``PUT /v1/print/setup``) and by the PRINTABILITY station after the user's own answer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from pydantic import ValidationError

from cadai_core.backends.api import ProfileRef
from cadai_core.printing import Calibration, PrintSetup

PRINT_DIR = "print"
SETUP_FILE = "setup.json"
CALIBRATION_DIR = "calibration"


class PrintStoreError(RuntimeError):
    """A stored file exists but cannot be read."""


def calibration_key(machine: ProfileRef, filament: ProfileRef) -> str:
    """A file-name-safe key of one (machine, filament) pair; two different pairs never share it."""
    raw = f"{machine.vendor}/{machine.name}|{filament.vendor}/{filament.name}"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_")[:120]
    return f"{slug}-{hashlib.sha256(raw.encode()).hexdigest()[:10]}"


def setup_identity(setup: PrintSetup) -> str:
    """Short id of what a person confirms: the profiles and the bed, not the flag or the note."""
    core = setup.model_dump(mode="json", exclude={"confirmed", "note"})
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:8]


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class PrintStore:
    def __init__(self, data_dir: Path) -> None:
        self.root = Path(data_dir) / PRINT_DIR

    # ------------------------------------------------------------------ setup

    @property
    def setup_path(self) -> Path:
        return self.root / SETUP_FILE

    def load_setup(self) -> PrintSetup | None:
        """The default setup; None when there is none; ``PrintStoreError`` when it is damaged."""
        try:
            text = self.setup_path.read_text("utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise PrintStoreError(f"{self.setup_path}: {exc}") from exc
        try:
            return PrintSetup.model_validate_json(text)
        except ValidationError as exc:
            raise PrintStoreError(f"{self.setup_path} is not a valid print setup: {exc}") from exc

    def save_setup(self, setup: PrintSetup) -> None:
        _atomic_write(self.setup_path, setup.model_dump_json(indent=2))

    # ------------------------------------------------------------------ calibration

    def calibration_path(self, machine: ProfileRef, filament: ProfileRef) -> Path:
        return self.root / CALIBRATION_DIR / f"{calibration_key(machine, filament)}.json"

    def load_calibration(self, machine: ProfileRef, filament: ProfileRef) -> Calibration | None:
        path = self.calibration_path(machine, filament)
        try:
            text = path.read_text("utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise PrintStoreError(f"{path}: {exc}") from exc
        try:
            return Calibration.model_validate_json(text)
        except ValidationError as exc:
            raise PrintStoreError(f"{path} is not a valid calibration: {exc}") from exc

    def save_calibration(self, calibration: Calibration) -> None:
        path = self.calibration_path(calibration.machine, calibration.filament)
        _atomic_write(path, calibration.model_dump_json(indent=2))
