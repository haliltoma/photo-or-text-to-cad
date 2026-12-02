#!/usr/bin/env python3
"""Smoke test of the FROZEN core (PyInstaller bundle). Standard library only.

    python smoke_core.py <path-to-cadai-core-binary> [--expect-sandbox auto|yes|no] [--attach DATA_DIR]

Checks, in order (each prints one line; the first failure exits 1):
  1. `--version`; the interpreter emulation (`-c`) the sandbox relies on.
  2. The daemon starts, answers `/v1/health` (cold start time is printed).
  3. The MCP server (stdio) lists its tools and serves a packaged guide (package data).
  4. If a strong sandbox exists on this OS: the REAL line takes a bundled L-bracket (build123d source)
     through analysis, approval and build, and an STL comes out whose size matches the model
     (sandbox worker works frozen). If none exists, the core must say so in plain words
     (no silent success, no crash); with --expect-sandbox yes this is a failure.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252; the core's messages are Turkish
    _stream.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parents[2]
FIX = REPO / "app" / "tests" / "fixtures" / "real-lbracket" / "projects"
RUN_SUB = next(FIX.glob("*/runs/*/submissions"))
T0 = time.monotonic()


def say(msg: str) -> None:
    print(f"[{time.monotonic() - T0:6.1f}s] {msg}", flush=True)


def fail(msg: str) -> "None":
    say(f"FAIL: {msg}")
    sys.exit(1)


def api(d, method: str, path: str, body: object | None = None, raw: bool = False):
    r = urllib.request.Request(
        f"http://127.0.0.1:{d.port}{path}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {d.token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            data = resp.read()
    except urllib.error.HTTPError as e:
        fail(f"{method} {path} -> {e.code} {e.read()[:400]!r}")
    return data if raw else json.loads(data or b"{}")



class Attached:
    """A daemon somebody else started (the packaged app): read its gate file, never stop it."""

    def __init__(self, data: Path) -> None:
        info = json.loads((data / "daemon.json").read_text(encoding="utf-8"))
        self.port, self.token = info["port"], info["token"]

    def stop(self) -> None:
        pass


class Daemon:
    def __init__(self, exe: str, data: Path, extra: list[str] | None = None) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("CADAI_")}
        self.log = open(data / "daemon.stderr.log", "wb")
        self.proc = subprocess.Popen(
            [exe, "daemon", "--data-dir", str(data), "--parent-watch", *(extra or [])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, env=env,
        )
        line = self._first_line()
        info = json.loads(line)
        self.port, self.token = info["port"], info["token"]

    def _first_line(self) -> str:
        box: list[str] = []
        t = threading.Thread(target=lambda: box.append(self.proc.stdout.readline().decode()), daemon=True)
        t.start()
        t.join(180)
        if not box or not box[0].strip():
            fail("daemon printed no handshake within 180 s")
        return box[0]

    def stop(self) -> None:
        try:
            self.proc.stdin.close()  # --parent-watch: EOF means shut down
            self.proc.wait(timeout=30)
        except Exception:  # noqa: BLE001
            self.proc.kill()
        self.log.close()


def mcp_session(exe: str, data: Path) -> None:
    """Initialize + tools/list + a guide call over stdio, hand-rolled JSON-RPC."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CADAI_")}
    p = subprocess.Popen(
        [exe, "mcp", "--data-dir", str(data), "--no-spawn"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
    )

    def send(obj: dict) -> None:
        p.stdin.write((json.dumps(obj) + "\n").encode())
        p.stdin.flush()

    def recv(want_id: int) -> dict:
        while True:
            line = p.stdout.readline()
            if not line:
                fail("MCP server closed stdout: " + p.stderr.read().decode()[-600:])
            msg = json.loads(line)
            if msg.get("id") == want_id:
                return msg

    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "smoke", "version": "0"}}})
        recv(1)
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = sorted(t["name"] for t in recv(2)["result"]["tools"])
        if names != ["line", "project"]:
            fail(f"MCP tools are {names}")
        send({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
              "params": {"name": "project", "arguments": {"action": "guide", "topic": "workflow"}}})
        res = recv(3)["result"]
        text = "".join(c.get("text", "") for c in res["content"])
        if res.get("isError") or "Workflow" not in text:
            fail(f"guide call failed: {text[:300]}")
        say(f"MCP ok: tools {names}; packaged guide served ({len(text)} chars)")
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            p.kill()


def stl_extent(blob: bytes) -> tuple[float, float, float]:
    """Bounding box of a binary or ASCII STL."""
    pts: list[tuple[float, float, float]] = []
    if blob[:5] == b"solid" and b"facet" in blob[:400]:
        for m in re.finditer(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", blob):
            pts.append(tuple(float(x) for x in m.groups()))  # type: ignore[arg-type]
    else:
        n = struct.unpack("<I", blob[80:84])[0]
        for i in range(n):
            vals = struct.unpack("<12fH", blob[84 + 50 * i: 84 + 50 * (i + 1)])
            pts += [tuple(vals[3 + 3 * k: 6 + 3 * k]) for k in range(3)]  # type: ignore[misc]
    return tuple(max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3))  # type: ignore[return-value]


def wait_run(d: Daemon, rid: str, want: set[str], timeout: float = 240) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        s = api(d, "GET", f"/v1/runs/{rid}/summary")
        if s["status"] in want:
            return s
        if s["status"] in ("halted", "cancelled", "completed") and s["status"] not in want:
            fail(f"run ended as {s['status']}: {json.dumps(s.get('blocking'))[:900]}")
        time.sleep(0.5)
    fail(f"run did not reach {want} in {timeout:.0f}s")


def real_line(d) -> str | None:
    """Returns None when the model was built; a message when the core reports a missing sandbox."""
    p = api(d, "POST", "/v1/projects", {"name": "smoke"})
    r = api(d, "POST", f"/v1/projects/{p['id']}/runs")
    rid = r["id"] if "id" in r else r["run_id"]
    api(d, "POST", f"/v1/runs/{rid}/inputs", {"kind": "text", "text": "L bracket 60x40x34, M4 holes"})
    api(d, "POST", f"/v1/runs/{rid}/advance")
    wait_run(d, rid, {"waiting_agent"})
    brief = (RUN_SUB / "01-analysis" / "design_brief" / "v2.txt").read_text(encoding="utf-8")
    api(d, "POST", f"/v1/runs/{rid}/submissions",
          {"station": "analysis", "work_id": "design_brief", "content": brief})
    api(d, "POST", f"/v1/runs/{rid}/advance")
    s = wait_run(d, rid, {"waiting_user"})
    qs = s["blocking"]["questions"]
    ids = [q["id"] for q in qs if q["id"].startswith("brief.approve")]
    if not ids:
        fail(f"no approval question: {json.dumps(qs)[:500]}")
    api(d, "POST", f"/v1/runs/{rid}/answers", {"answers": {i: "Onayla" for i in ids}})
    s = wait_run(d, rid, {"waiting_agent", "waiting_user"})
    if not any(w["id"] == "model_source" for w in (s["blocking"] or {}).get("work", [])):
        fail(f"line does not ask for the model source: {json.dumps(s['blocking'])[:600]}")
    src = (RUN_SUB / "03-build" / "model_source" / "v2.txt").read_text(encoding="utf-8")
    api(d, "POST", f"/v1/runs/{rid}/submissions",
          {"station": "build", "work_id": "model_source", "content": src})
    api(d, "POST", f"/v1/runs/{rid}/advance")
    t = time.monotonic()
    end = t + 300
    while time.monotonic() < end:
        s = api(d, "GET", f"/v1/runs/{rid}/summary")
        st = {x["id"]: x["status"] for x in s["stations"]}
        if st.get("build") == "passed":
            break
        if s["status"] == "halted":
            msgs = " ".join(c.get("message") or "" for c in (s["blocking"] or {}).get("checks", []))
            if "sandbox" in msgs.lower():
                return msgs  # the core says, in words, that this OS has no strong sandbox
            fail(f"build halted: {json.dumps(s['blocking'])[:1200]}")
        time.sleep(0.5)
    else:
        fail("build did not pass in 300 s")
    say(f"build passed in {time.monotonic() - t:.1f}s (sandboxed build123d worker ran frozen)")
    arts = api(d, "GET", f"/v1/runs/{rid}/artifacts?current=true")["artifacts"]
    stl = [a for a in arts if a.get("kind") == "stl"]
    if not stl:
        fail("no STL artifact: " + ", ".join(f"{a.get('kind')}" for a in arts))
    blob = api(d, "GET", f"/v1/runs/{rid}/artifacts/{stl[0]['id']}/content", raw=True)
    dims = sorted(round(x, 1) for x in stl_extent(blob))
    if dims != [34.0, 40.0, 60.0]:
        fail(f"STL bounding box {dims} is not 34 x 40 x 60")
    say(f"STL ok: {len(blob)} bytes, bounding box {dims} mm")
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--expect-sandbox", choices=["auto", "yes", "no"], default="auto")
    ap.add_argument("--attach", metavar="DATA_DIR", help="use the daemon already running on this data dir")
    a = ap.parse_args()
    exe = str(Path(a.exe).resolve())

    out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=300)
    if out.returncode != 0 or not out.stdout.startswith("cadai-core "):
        fail(f"--version: rc={out.returncode} {out.stdout!r} {out.stderr[-300:]!r}")
    say(f"version: {out.stdout.strip()}")
    out = subprocess.run([exe, "-I", "-S", "-c", "import sys;print(sys.argv[1:])", "a", "b"],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0 or "['a', 'b']" not in out.stdout:
        fail(f"interpreter emulation (-I -S -c): rc={out.returncode} {out.stdout!r} {out.stderr[-300:]!r}")
    say("interpreter emulation ok (-I -S -c)")

    data = Path(a.attach) if a.attach else Path(tempfile.mkdtemp(prefix="cadai-smoke-"))
    d = None
    try:
        if a.attach:
            d = Attached(data)
            health = api(d, "GET", "/v1/health")
            say(f"attached to the running daemon: {health}")
        else:
            t = time.monotonic()
            d = Daemon(exe, data)
            health = None
            while time.monotonic() - t < 120:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{d.port}/v1/health", timeout=5) as r:
                        health = json.loads(r.read())
                    break
                except OSError:
                    time.sleep(0.2)
            if not health or health.get("status") != "ok":
                fail(f"health: {health}")
            say(f"daemon healthy after {time.monotonic() - t:.1f}s: {health}")
        mcp_session(exe, data)
        no_sandbox = real_line(d)
        if no_sandbox is None:
            if a.expect_sandbox == "no":
                fail("expected NO sandbox on this OS, but the build worked")
            say("SMOKE OK (model built in the sandbox)")
        else:
            say(f"core says: {no_sandbox[:400]}")
            if a.expect_sandbox == "yes":
                fail("a strong sandbox was expected but the core reports none")
            say("SMOKE OK (no strong sandbox on this OS: reported clearly, nothing was run)")
    finally:
        if d:
            d.stop()
        if not a.attach:
            shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
