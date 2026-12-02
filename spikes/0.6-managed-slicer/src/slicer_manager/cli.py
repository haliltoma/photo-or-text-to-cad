"""slicer_manager command line: check | install | smoke | activate | slice | status."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import github, install as install_mod, manager, state
from .httpcache import NetworkUnavailable


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


def cmd_check(a) -> int:
    rel = github.latest_stable()
    st = state.load()
    installed = (install_mod.home() / rel.version / "install.json").exists()
    _print({"latest_stable": rel.version, "published_at": rel.published_at,
            "asset": rel.asset.name, "size": rel.asset.size, "published_sha256": rel.asset.sha256,
            "integrity": "published digest" if rel.asset.sha256 else "none published (TOFU)",
            "installed": installed, "active": (st.get("active") or {}).get("version")})
    return 0


def cmd_install(a) -> int:
    try:
        i = install_mod.install(a.version)
    except install_mod.ChecksumMismatch as e:
        print(f"REJECTED: {e}", file=sys.stderr)
        return 2
    _print(i.meta)
    return 0


def cmd_smoke(a) -> int:
    res = manager.run_smoke(a.target, a.profile_tag)
    for s in res.scenarios:
        print(f"[{'PASS' if s.ok else 'FAIL'}] {s.label}" + (f"  ({s.error})" if s.error else ""))
        for c in s.checks:
            if not c.ok:
                print(f"       {c.name}: expected {c.expected}, got {c.actual}")
    print(f"smoke {res.slicer_version} (profiles {res.profile_tag}): {'PASS' if res.ok else 'FAIL'}")
    if a.json:
        _print(res.as_dict())
    return 0 if res.ok else 1


def cmd_activate(a) -> int:
    r = manager.activate(a.target)
    if r.activated:
        print(f"activated {r.version}")
        return 0
    print(f"NOT activated: {r.version} failed the smoke test; active stays {r.active}", file=sys.stderr)
    for x in r.reasons:
        print(f"  - {x}", file=sys.stderr)
    return 1


def cmd_slice(a) -> int:
    out = manager.slice_active(Path(a.model), a.vendor, a.machine, a.process, a.filament,
                               a.bed_type, Path(a.out), a.profile_tag)
    _print(out)
    return 0 if out["verified"] else 3


def cmd_status(a) -> int:
    _print(state.load())
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="slicer_manager")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="newest stable release + asset for this platform").set_defaults(fn=cmd_check)
    s = sub.add_parser("install", help="download, verify, unpack"); s.add_argument("version", default="latest", nargs="?")
    s.set_defaults(fn=cmd_install)
    s = sub.add_parser("smoke", help="run the smoke test"); s.add_argument("target", help="version or path")
    s.add_argument("--profile-tag"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=cmd_smoke)
    s = sub.add_parser("activate", help="activate only if the smoke test passes"); s.add_argument("target")
    s.set_defaults(fn=cmd_activate)
    s = sub.add_parser("slice", help="slice an STL with the active version")
    s.add_argument("model"); s.add_argument("--vendor", required=True)
    s.add_argument("--machine", required=True); s.add_argument("--process", required=True)
    s.add_argument("--filament", required=True)
    s.add_argument("--bed-type", required=True, help="always explicit, e.g. 'Textured PEI Plate'")
    s.add_argument("--out", required=True); s.add_argument("--profile-tag"); s.set_defaults(fn=cmd_slice)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except NetworkUnavailable as e:
        print(f"network unavailable and no cache: {e}", file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
