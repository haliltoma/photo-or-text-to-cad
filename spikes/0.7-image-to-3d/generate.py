#!/usr/bin/env python
"""Single-image -> untextured 3D mesh, locally, on Apple Silicon (MLX).

    uv run python generate.py --image <path> --out <dir>

Model: Hunyuan3D-2.1 shape pipeline (MLX port by dgrauet, commit pinned in fetch_repo.sh).
Writes <out>/<name>.stl, <name>.glb, <name>.json (+ <name>-sheet.png with --sheet).
The JSON report is written even on failure/timeout (status != "ok").

Provider-style contract (kept plain on purpose):
  input : image path (+ optional knobs)
  output: mesh files + JSON {status, timings_s, memory, mesh, params, ...}
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import re
import resource
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(HERE / "hf-cache"))
os.environ.setdefault("U2NET_HOME", str(HERE / "hf-cache" / "u2net"))  # rembg weights stay in the spike dir

REPO_DIR = HERE / "repos" / "dgrauet-hy21"
MODEL_REPO = "dgrauet/hunyuan3d-2.1-mlx"
REPO_COMMIT = "5fe21945b790fbb7fb28c510e89babd7b9feabe6"
GB = 1024 ** 3


# --------------------------------------------------------------------------- #
# system probes
# --------------------------------------------------------------------------- #
def _sysctl(name: str) -> str:
    return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=10).stdout.strip()


def swap_used_gb() -> float:
    m = re.search(r"used = ([\d.]+)([MG])", _sysctl("vm.swapusage"))
    if not m:
        return 0.0
    v = float(m.group(1))
    return v / 1024 if m.group(2) == "M" else v


def free_pct() -> int | None:
    try:
        return int(_sysctl("kern.memorystatus_level"))
    except ValueError:
        return None


def _rusage_v4() -> tuple[float, float]:
    """(current phys_footprint GB, lifetime max phys_footprint GB) via libproc."""
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
    buf = (ctypes.c_uint64 * 40)()
    rc = libproc.proc_pid_rusage(os.getpid(), 4, ctypes.byref(buf))  # RUSAGE_INFO_V4
    if rc != 0:
        return 0.0, 0.0
    # uuid occupies the first 2 u64 slots; ri_phys_footprint is field 7, ri_lifetime_max_phys_footprint field 28
    return buf[2 + 7] / GB, buf[2 + 28] / GB


def peak_rss_gb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / GB  # bytes on macOS


def machine_info() -> dict:
    return {
        "chip": _sysctl("machdep.cpu.brand_string"),
        "memory_gb": round(int(_sysctl("hw.memsize")) / GB, 1),
        "os": platform.platform(),
        "python": platform.python_version(),
    }


# --------------------------------------------------------------------------- #
# watchdog: samples memory/swap, enforces time + swap limits, writes the report on abort
# --------------------------------------------------------------------------- #
class Watchdog(threading.Thread):
    def __init__(self, report: dict, report_path: Path, timeout_s: float, swap_limit_gb: float, interval: float = 3.0):
        super().__init__(daemon=True)
        self.report, self.report_path = report, report_path
        self.timeout_s, self.swap_limit_gb, self.interval = timeout_s, swap_limit_gb, interval
        self.t0 = time.time()
        self.swap0 = swap_used_gb()
        self.swap_peak = self.swap0
        self.min_free = 100
        self.max_probe_latency = 0.0
        self.samples: list[dict] = []
        self.stage = "start"
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        while not self._halt.wait(self.interval):
            p0 = time.time()
            swap = swap_used_gb()
            free = free_pct()
            latency = time.time() - p0  # how long a trivial syscall round-trip took: responsiveness proxy
            cur, _ = _rusage_v4()
            self.swap_peak = max(self.swap_peak, swap)
            self.max_probe_latency = max(self.max_probe_latency, latency)
            if free is not None:
                self.min_free = min(self.min_free, free)
            el = time.time() - self.t0
            self.samples.append({"t": round(el, 1), "stage": self.stage, "footprint_gb": round(cur, 2),
                                 "swap_gb": round(swap, 2), "free_pct": free})
            if swap - self.swap0 > self.swap_limit_gb:
                self._abort("killed_swap", f"swap grew by {swap - self.swap0:.1f} GB (> {self.swap_limit_gb} GB) during stage '{self.stage}'")
            if el > self.timeout_s:
                self._abort("timeout", f"exceeded {self.timeout_s:.0f}s during stage '{self.stage}'")

    def summary(self) -> dict:
        cur, peak_fp = _rusage_v4()
        return {
            "peak_rss_gb": round(peak_rss_gb(), 2),
            "peak_phys_footprint_gb": round(peak_fp, 2),
            "swap_at_start_gb": round(self.swap0, 2),
            "swap_peak_gb": round(self.swap_peak, 2),
            "swap_growth_gb": round(self.swap_peak - self.swap0, 2),
            "min_free_memory_pct": self.min_free,
            "max_probe_latency_s": round(self.max_probe_latency, 3),
            "sample_interval_s": self.interval,
            "samples": self.samples[:: max(1, len(self.samples) // 120)],
        }

    def _abort(self, status: str, msg: str) -> None:
        self.report.update(status=status, error=msg)
        self.report["memory"] = self.summary()
        self.report["timings_s"]["total"] = round(time.time() - self.t0, 2)
        self.report_path.write_text(json.dumps(self.report, indent=2))
        print(f"[watchdog] {status}: {msg}", file=sys.stderr, flush=True)
        os._exit(124 if status == "timeout" else 125)


# --------------------------------------------------------------------------- #
# model loading (the MLX files do not need torch; stub the package __init__ files that do)
# --------------------------------------------------------------------------- #
def load_pipeline_module():
    if not (REPO_DIR / ".git").exists():
        raise RuntimeError(f"model code missing: run ./fetch_repo.sh first ({REPO_DIR})")
    pkg = REPO_DIR / "hy3dshape" / "hy3dshape"
    stubs = {
        "hy3dshape": REPO_DIR / "hy3dshape",
        "hy3dshape.hy3dshape": pkg,
        "hy3dshape.hy3dshape.models": pkg / "models",
        "hy3dshape.hy3dshape.models.autoencoders": pkg / "models" / "autoencoders",
        "hy3dshape.hy3dshape.models.denoisers": pkg / "models" / "denoisers",
    }
    for name, path in stubs.items():
        m = types.ModuleType(name)
        m.__path__ = [str(path)]
        sys.modules[name] = m
    import importlib
    return importlib.import_module("hy3dshape.hy3dshape.pipeline_mlx")


# --------------------------------------------------------------------------- #
# image preparation (mirrors upstream: rembg -> recenter with 15% border -> white bg)
# --------------------------------------------------------------------------- #
def prepare_image(path: str, use_rembg: bool, size: int = 512, border_ratio: float = 0.15):
    import numpy as np
    from PIL import Image

    img = Image.open(path).convert("RGBA")
    arr = np.asarray(img)
    has_alpha = arr[..., 3].min() < 250
    info = {"had_alpha": bool(has_alpha), "background_removal": None}
    if not has_alpha and use_rembg:
        from rembg import new_session, remove  # upstream default session (u2net)
        img = remove(img, session=new_session("u2net"))  # explicit: newer rembg defaults to bria-rmbg (non-commercial 1 GB)
        info["background_removal"] = "rembg-u2net"
        arr = np.asarray(img)
    elif has_alpha:
        info["background_removal"] = "input alpha"
    mask = arr[..., 3] > 8
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        raise ValueError("input image is empty after background removal")
    crop = img.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    side = int(size * (1 - border_ratio))
    s = side / max(crop.size)
    crop = crop.resize((max(1, round(crop.width * s)), max(1, round(crop.height * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    canvas.alpha_composite(crop, ((size - crop.width) // 2, (size - crop.height) // 2))
    white = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    white.alpha_composite(canvas)
    return white.convert("RGB"), info


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--name", help="output basename (default: image stem)")
    ap.add_argument("--steps", type=int, default=30, help="flow-matching steps (upstream default 50)")
    ap.add_argument("--guidance", type=float, default=5.0)
    ap.add_argument("--octree", type=int, default=256, help="marching-cubes grid resolution (upstream default 384)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-rembg", action="store_true", help="do not remove background (image must be a clean cut-out)")
    ap.add_argument("--timeout-s", type=float, default=2400, help="hard limit (default 40 min)")
    ap.add_argument("--swap-limit-gb", type=float, default=6.0, help="abort if swap grows by more than this")
    ap.add_argument("--sheet", action="store_true", help="also write <name>-sheet.png contact sheet")
    ap.add_argument("--weights", default=MODEL_REPO, help="HF repo id or local dir")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = args.name or Path(args.image).stem
    report_path = out / f"{name}.json"
    report: dict = {
        "schema": 1,
        "status": "running",
        "error": None,
        "name": name,
        "input": {"path": str(args.image)},
        "model": {
            "name": "Hunyuan3D-2.1 shape (MLX port, geometry only)",
            "weights": args.weights,
            "code_repo": f"https://github.com/dgrauet/Hunyuan3D-2.1-mlx@{REPO_COMMIT}",
            "license": "Tencent Hunyuan 3D 2.1 Community License (not valid in EU/UK/South Korea)",
        },
        "params": {"steps": args.steps, "guidance": args.guidance, "octree": args.octree, "seed": args.seed, "dtype": "float16"},
        "machine": machine_info(),
        "timings_s": {},
        "scale_is_estimated": True,
    }
    wd = Watchdog(report, report_path, args.timeout_s, args.swap_limit_gb)
    wd.start()
    T = report["timings_s"]
    t_start = time.time()

    def stage(label: str):
        wd.stage = label
        print(f"[stage] {label}", flush=True)
        return time.time()

    try:
        import mlx.core as mx
        import numpy as np
        import trimesh

        t = stage("preprocess")
        image, info = prepare_image(args.image, use_rembg=not args.no_rembg)
        report["input"].update(info)
        T["preprocess"] = round(time.time() - t, 2)

        t = stage("load_weights")
        mod = load_pipeline_module()
        pipe = mod.ShapePipeline.from_pretrained(args.weights)
        mx.eval(pipe.dit.parameters())
        T["load_weights"] = round(time.time() - t, 2)

        mx.random.seed(args.seed)
        t = stage("encode_image")
        cond = pipe.image_encoder(pipe.preprocess_image(image), value_range=(-1, 1))
        uncond = pipe.image_encoder.unconditional_embedding(1)
        mx.eval(cond, uncond)
        T["encode_image"] = round(time.time() - t, 2)

        t = stage("denoise")
        n_lat, lat_dim = pipe.vae.latent_shape
        latents = mx.random.normal((1, n_lat, lat_dim), dtype=pipe.dtype)
        import numpy as _np
        sigmas = _np.linspace(0, 1, args.steps)
        pipe.scheduler.set_timesteps(args.steps, sigmas=sigmas)
        # Upstream Hunyuan3D appends terminal sigma 1.0 (t runs 0->1). mlx-arsenal >= 0.19 appends 0.0
        # (diffusers convention), which makes the last Euler step jump backwards and destroys the shape.
        pipe.scheduler.sigmas = mx.concatenate([pipe.scheduler.sigmas[:-1], mx.ones((1,), dtype=mx.float32)])
        step_times = []
        for i in range(args.steps):
            ts = time.time()
            tt = pipe.scheduler.timesteps[i]
            lat_in = mx.concatenate([latents, latents], axis=0)
            ctx = mx.concatenate([cond, uncond], axis=0)
            tb = mx.broadcast_to(tt, (2,)) / pipe.scheduler.num_train_timesteps
            pred = pipe.dit(lat_in, tb, {"main": ctx})
            mx.eval(pred)
            pc, pu = pred[:1], pred[1:]
            pred = pu + args.guidance * (pc - pu)
            latents = pipe.scheduler.step(pred, tt, latents).astype(pipe.dtype)
            mx.eval(latents)
            step_times.append(time.time() - ts)
            print(f"  step {i + 1}/{args.steps} {step_times[-1]:.1f}s", flush=True)
        T["denoise_total"] = round(time.time() - t, 2)
        T["denoise_step_first"] = round(step_times[0], 2)
        T["denoise_step_mean"] = round(sum(step_times) / len(step_times), 2)
        pipe.dit = None  # free the 5.7 GB DiT before decoding (same as upstream pipeline)
        import gc
        gc.collect()

        t = stage("vae_decode+marching_cubes")
        import skimage.measure as skm
        mc_time = {"s": 0.0}
        real_mc = skm.marching_cubes

        def timed_mc(*a, **kw):
            ts = time.time()
            r = real_mc(*a, **kw)
            mc_time["s"] += time.time() - ts
            return r

        skm.marching_cubes = timed_mc
        mesh = pipe.vae.decode_to_mesh(latents, bounds=1.01, octree_resolution=args.octree, num_chunks=10000, mc_level=0.0)
        skm.marching_cubes = real_mc
        mesh.faces = mesh.faces[:, ::-1]  # outward winding, as upstream
        T["vae_decode_total"] = round(time.time() - t, 2)
        T["marching_cubes"] = round(mc_time["s"], 2)
        T["vae_sdf_query"] = round(T["vae_decode_total"] - T["marching_cubes"], 2)
        report["memory_mlx_peak_gb"] = round(mx.get_peak_memory() / GB, 2)

        t = stage("export")
        mesh = trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces, process=False)
        mesh.export(out / f"{name}.stl")
        mesh.export(out / f"{name}.glb")
        report["outputs"] = {"stl": f"{name}.stl", "glb": f"{name}.glb"}
        T["export"] = round(time.time() - t, 2)

        t = stage("metrics")
        from mesh_metrics import mesh_metrics
        report["mesh"] = mesh_metrics(mesh)
        T["metrics"] = round(time.time() - t, 2)

        if args.sheet:
            t = stage("sheet")
            from render_sheet import make_sheet
            make_sheet(args.image, mesh, str(out / f"{name}-sheet.png"), title=name)
            report["outputs"]["sheet"] = f"{name}-sheet.png"
            T["sheet"] = round(time.time() - t, 2)

        report["status"] = "ok"
    except BaseException as e:  # noqa: BLE001 - record any failure verbatim
        import traceback
        report["status"] = "error"
        report["error"] = f"{type(e).__name__}: {e}"
        report["traceback"] = traceback.format_exc()
        print(report["traceback"], file=sys.stderr)
    finally:
        wd.stop()
        T["total"] = round(time.time() - t_start, 2)
        report["memory"] = wd.summary()
        report_path.write_text(json.dumps(report, indent=2))
    print(f"[done] status={report['status']} total={T['total']}s report={report_path}")
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
