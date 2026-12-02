"""Spike core: build a filleted, drilled box, export STEP/STL/3MF, measure volume.

Heavy imports (build123d/OCP, trimesh) are done lazily inside the functions so
that `--serve` and `--version` do not pay for them (lazy-import experiment).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# Part parameters (mm). Analytic volume is in expected_volume().
LENGTH, WIDTH, HEIGHT = 40.0, 30.0, 20.0
FILLET_R = 3.0
HOLE_D = 10.0


def expected_volume() -> float:
    import math

    footprint = LENGTH * WIDTH - (4 - math.pi) * FILLET_R**2
    return footprint * HEIGHT - math.pi * (HOLE_D / 2) ** 2 * HEIGHT


def build_part():
    from build123d import Box, Cylinder, fillet, Axis

    box = Box(LENGTH, WIDTH, HEIGHT)
    box = fillet(box.edges().filter_by(Axis.Z), FILLET_R)
    return box - Cylinder(HOLE_D / 2, HEIGHT * 2)


def run_export(out: Path) -> dict:
    t0 = time.perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    part = build_part()
    t_build = time.perf_counter()

    from build123d import export_step, export_stl, Mesher

    step, stl, mf = out / "part.step", out / "part.stl", out / "part.3mf"
    export_step(part, str(step))
    export_stl(part, str(stl), tolerance=0.01, angular_tolerance=0.1)
    m = Mesher()
    m.add_shape(part, linear_deflection=0.01, angular_deflection=0.1)
    m.write(str(mf))
    t_export = time.perf_counter()

    import trimesh

    mesh = trimesh.load(stl)
    result = {
        "volume_mm3": float(mesh.volume),
        "expected_volume_mm3": expected_volume(),
        "watertight": bool(mesh.is_watertight),
        "faces": int(len(mesh.faces)),
        "files": {p.name: p.stat().st_size for p in (step, stl, mf)},
        "timings_s": {
            "build": round(t_build - t0, 3),
            "export": round(t_export - t_build, 3),
            "measure": round(time.perf_counter() - t_export, 3),
        },
    }
    (out / "result.json").write_text(json.dumps(result, indent=2))
    return result


HEAVY_LOADED = False


def _preload() -> None:
    global HEAVY_LOADED
    import build123d, trimesh  # noqa: F401, E401

    HEAVY_LOADED = True


def serve(preload: bool = False) -> None:
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, obj: dict) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                self._send(200, {"status": "ok", "version": "0.0.1", "heavy_loaded": HEAVY_LOADED})
            else:
                self.send_error(404)

        def do_POST(self):  # noqa: N802
            # Daemon-mode probe: POST /export {"out": "<dir>"} runs the same job as --out.
            if self.path == "/export":
                n = int(self.headers.get("Content-Length", 0))
                out = Path(json.loads(self.rfile.read(n))["out"])
                self._send(200, run_export(out))
            else:
                self.send_error(404)

        def log_message(self, *args):
            pass

    if preload:
        import threading

        threading.Thread(target=_preload, daemon=True).start()
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    # Machine-readable line for the parent process.
    print(json.dumps({"event": "listening", "host": "127.0.0.1", "port": httpd.server_address[1]}), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cadai-core-spike")
    ap.add_argument("--out", type=Path, help="output directory for the export run")
    ap.add_argument("--serve", action="store_true", help="start the 127.0.0.1 health endpoint")
    ap.add_argument("--preload", action="store_true", help="with --serve: import OCP/trimesh in the background after start")
    ap.add_argument("--import-only", action="store_true", help="import heavy libs and exit (startup probe)")
    args = ap.parse_args(argv)

    if args.import_only:
        import build123d, trimesh  # noqa: F401, E401

        print(json.dumps({"event": "imported"}))
        return 0
    if args.serve:
        serve(preload=args.preload)
        return 0
    if args.out:
        print(json.dumps(run_export(args.out)))
        return 0
    ap.error("one of --out, --serve, --import-only is required")
    return 2


if __name__ == "__main__":
    sys.exit(main())
