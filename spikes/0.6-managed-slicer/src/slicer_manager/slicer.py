"""Locate an OrcaSlicer binary and run it headless (CLI slicing only, never the GUI)."""

from __future__ import annotations

import json
import os
import plistlib
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .paths import home


class SlicerNotFound(RuntimeError):
    pass


@dataclass(frozen=True)
class Slicer:
    version: str
    binary: Path
    root: Path  # directory that was resolved (version dir, .app, or the binary itself)


def _binary_in(root: Path) -> Path | None:
    if root.is_file() and os.access(root, os.X_OK):
        return root
    if root.suffix == ".app":
        cand = root / "Contents" / "MacOS" / "OrcaSlicer"
        return cand if cand.exists() else None
    for pat in ("*.app/Contents/MacOS/OrcaSlicer", "orca-slicer.exe", "OrcaSlicer/orca-slicer.exe",
                "squashfs-root/AppRun", "*/orca-slicer.exe"):
        hits = sorted(root.glob(pat))
        if hits:
            return hits[0]
    # test doubles / custom layouts: explicit marker file
    marker = root / "binary.txt"
    if marker.exists():
        return root / marker.read_text().strip()
    return None


def _app_version(binary: Path) -> str | None:
    plist = binary.parent.parent / "Info.plist"
    if plist.exists():
        with open(plist, "rb") as f:
            return plistlib.load(f).get("CFBundleShortVersionString")
    return None


def resolve(spec: str | Path) -> Slicer:
    """`spec` is an installed version (dir name under slicers/) or a path to an .app/binary/dir."""
    p = Path(str(spec)).expanduser()
    if not p.exists():
        p = home() / str(spec).lstrip("v")
    if not p.exists():
        raise SlicerNotFound(f"no installed version or path {spec!r}")
    binary = _binary_in(p)
    if binary is None:
        raise SlicerNotFound(f"no OrcaSlicer binary under {p}")
    meta = p / "install.json"
    if meta.exists():
        version = json.loads(meta.read_text())["version"]
    else:
        version = _app_version(binary) or p.name
    return Slicer(version=version, binary=binary, root=p)


@dataclass
class RunResult:
    returncode: int | None
    stdout: str
    stderr: str
    cmd: list[str]
    timed_out: bool = False
    gcode: Path | None = None
    extra: dict = field(default_factory=dict)


def run_cli(slicer: Slicer, args: list[str], outdir: Path, datadir: Path,
            timeout: float = 300.0) -> RunResult:
    """Run one CLI invocation in its own process group so a hang can be killed without touching
    any other OrcaSlicer instance (e.g. the user's GUI). `--datadir` isolates user config."""
    outdir.mkdir(parents=True, exist_ok=True)
    datadir.mkdir(parents=True, exist_ok=True)
    cmd = [str(slicer.binary), "--datadir", str(datadir), "--outputdir", str(outdir), *args]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, start_new_session=True,
                            cwd=datadir.parent)  # 2.4.x drops `NNNNN.log` into the cwd
    try:
        out, err = proc.communicate(timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)  # our own group only
        out, err = proc.communicate()
        timed_out = True
    # On macOS no result.json is written; the only explanation of a failure may be in these logs.
    for log in sorted(datadir.parent.glob("[0-9]*.log")):
        err += f"\n[{log.name}] {log.read_text(errors='replace').strip()}"
    gcodes = sorted(outdir.glob("*.gcode"))
    return RunResult(None if timed_out else proc.returncode, out, err, cmd, timed_out,
                     gcodes[0] if gcodes else None)


def slice_model(slicer: Slicer, model: Path, machine: Path, process: Path, filaments: list[Path],
                bed_type: str, workdir: Path, overrides: dict[str, str] | None = None,
                timeout: float = 300.0) -> RunResult:
    """Slice with explicit profile files. `bed_type` is mandatory: the CLI default (Cool Plate)
    makes many profiles fail with exit code -61."""
    if not bed_type:
        raise ValueError("bed_type must be given explicitly")
    args = ["--load-settings", f"{machine};{process}",
            "--load-filaments", ";".join(str(f) for f in filaments),
            "--curr-bed-type", bed_type, "--arrange", "1", "--slice", "0"]
    for k, v in (overrides or {}).items():
        args.append(f"--{k.replace('_', '-')}={v}")
    args.append(str(model))
    return run_cli(slicer, args, workdir / "out", workdir / "datadir", timeout)
