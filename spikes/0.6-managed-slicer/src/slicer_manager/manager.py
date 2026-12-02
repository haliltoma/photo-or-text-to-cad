"""Policy layer: smoke-test gate, activation, rollback-safe state, slicing with the active version."""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import github, slicer as slicer_mod, smoke as smoke_mod, state
from .gcode import parse_config, report
from .inherit import expected_values
from .paths import home
from .profiles import ProfileSource


def default_profile_tag(s: slicer_mod.Slicer) -> str:
    """Profiles of the same git tag as the slicer when it is a managed install; for an unmanaged
    path (e.g. a user's old app) the newest stable tag, so an old slicer is judged against the
    current reference profiles."""
    if (s.root / "install.json").exists():
        return f"v{s.version}"
    return github.latest_stable().tag


def run_smoke(spec: str | Path, profile_tag: str | None = None,
              scenarios=None) -> smoke_mod.SmokeResult:
    s = slicer_mod.resolve(spec)
    result = smoke_mod.run(s, profile_tag or default_profile_tag(s), scenarios)
    if (s.root / "install.json").exists():
        (s.root / "smoke.json").write_text(json.dumps(result.as_dict(), indent=2, default=str))
    return result


@dataclass
class Activation:
    activated: bool
    version: str
    active: str | None
    reasons: list[str] = field(default_factory=list)


def activate(spec: str | Path, smoke_fn: Callable[..., smoke_mod.SmokeResult] = run_smoke) -> Activation:
    """Mark `spec` active only if the smoke test passes. On failure the previous active
    version stays untouched and the reason is stored under `quarantine`."""
    s = slicer_mod.resolve(spec)
    st = state.load()
    try:
        result = smoke_fn(spec)
        ok, reasons, tag = result.ok, result.failures(), result.profile_tag
    except Exception as e:  # a crashing test is a failed test, never an activation
        ok, reasons, tag = False, [f"smoke test crashed: {e!r}"], None
    entry = {"at": state.now(), "version": s.version, "profile_tag": tag}
    if ok:
        prev = st.get("active")
        st["previous"] = prev if prev and prev.get("version") != s.version else st.get("previous")
        st["active"] = {"version": s.version, "binary": str(s.binary), "root": str(s.root),
                        "activated_at": state.now(), "profile_tag": tag}
        st["quarantine"].pop(s.version, None)
        st["history"].append({**entry, "event": "activated"})
    else:
        st["quarantine"][s.version] = {**entry, "reasons": reasons}
        st["history"].append({**entry, "event": "rejected", "reasons": reasons})
    state.save(st)
    a = st.get("active")
    return Activation(ok, s.version, a["version"] if a else None, reasons)


def active_slicer() -> tuple[slicer_mod.Slicer, dict]:
    st = state.load()
    a = st.get("active")
    if not a:
        raise slicer_mod.SlicerNotFound("no active slicer: run `install` then `activate`")
    return slicer_mod.resolve(a["root"]), a


def slice_active(model: Path, vendor: str, machine: str, process: str, filament: str,
                 bed_type: str, out: Path, profile_tag: str | None = None,
                 timeout: float = 600.0) -> dict:
    """Slice with the active version, then re-verify the G-code against the independently resolved
    profiles (config echo + commanded temperatures). Returns provenance and the G-code report."""
    s, a = active_slicer()
    tag = profile_tag or a.get("profile_tag") or f"v{s.version}"
    src = ProfileSource(tag)
    with tempfile.TemporaryDirectory(prefix="slice-") as td:
        work = Path(td)
        m, p, f = src.materialize_tree(vendor, machine, process, filament, work / "profiles")
        rm, _ = src.resolve("machine", machine, vendor)
        rp, _ = src.resolve("process", process, vendor)
        rf, _ = src.resolve("filament", filament, vendor)
        exp = expected_values(rm.values, rp.values, rf.values, bed_type)
        r = slicer_mod.slice_model(s, model, m, p, [f], bed_type, work, timeout=timeout)
        if r.timed_out or r.returncode != 0 or r.gcode is None:
            raise RuntimeError(f"slicer failed rc={r.returncode} timed_out={r.timed_out}: "
                               f"{r.stderr.strip()[-300:]}")
        checks, rep = smoke_mod.check_gcode(exp, rm.values, bed_type, r.gcode, False)
        verify = [c for c in checks if c.name.startswith(("config:", "body:"))]
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(r.gcode, out)
        install_meta = {}
        if (s.root / "install.json").exists():
            install_meta = json.loads((s.root / "install.json").read_text())
    return {
        "gcode": str(out),
        "provenance": {"slicer": s.version, "slicer_sha256": install_meta.get("sha256"),
                       "profile_tag": tag, "bed_type": bed_type, "vendor": vendor, "machine": machine,
                       "process": process, "filament": filament, "cmd": r.cmd},
        "report": rep.as_dict(),
        "verified": all(c.ok for c in verify),
        "mismatches": [f"{c.name}: expected {c.expected} got {c.actual}" for c in verify if not c.ok],
    }
