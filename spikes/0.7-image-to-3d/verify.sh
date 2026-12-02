#!/usr/bin/env bash
# Smoke test: if weights are cached, generate one mesh at the smallest setting and check
# that the mesh is non-empty and the JSON report has the expected fields. Exit 0 only if all hold.
# Expected duration on a base M4 / 16 GB: ~4 minutes (weights load ~10 s, 10 DiT steps ~16 s each, decode ~1 min).
set -euo pipefail
cd "$(dirname "$0")"
export HF_HOME="$PWD/hf-cache" UV_CACHE_DIR="$PWD/hf-cache/uv-cache" HF_HUB_OFFLINE=1
echo "verify.sh: expected duration ~4 min (10 steps, octree 128); only one generation may run at a time."

fail() { echo "FAIL: $*" >&2; exit 1; }

[ -d repos/dgrauet-hy21/.git ] || fail "model code missing; run ./fetch_repo.sh"
ls hf-cache/hub/models--dgrauet--hunyuan3d-2.1-mlx/snapshots/*/dit.safetensors >/dev/null 2>&1 \
  || fail "weights not cached in hf-cache/ (download once with: uv run python -c \"from huggingface_hub import snapshot_download as s; s('dgrauet/hunyuan3d-2.1-mlx', allow_patterns=['config.json','split_model.json','image_encoder.safetensors','dit.safetensors','vae.safetensors'])\")"
pgrep -f "python[0-9.]* generate\.py --image" >/dev/null && fail "another generation is running"

OUT="work/verify"
rm -rf "$OUT"
uv run python generate.py --image inputs/figure.png --out "$OUT" --name verify --steps 10 --octree 128 --timeout-s 900 \
  || fail "generate.py returned non-zero (see $OUT/verify.json)"

uv run python - "$OUT" <<'PY'
import json, sys
from pathlib import Path
import trimesh
out = Path(sys.argv[1])
rep = json.loads((out / "verify.json").read_text())
def need(cond, msg):
    if not cond:
        print("FAIL:", msg, file=sys.stderr); sys.exit(1)
need(rep.get("status") == "ok", f"status={rep.get('status')} error={rep.get('error')}")
for k in ("timings_s", "memory", "mesh", "params", "model", "outputs"):
    need(k in rep, f"missing report field {k}")
for k in ("total", "load_weights", "denoise_total", "vae_decode_total"):
    need(k in rep["timings_s"], f"missing timings_s.{k}")
for k in ("peak_rss_gb", "peak_phys_footprint_gb", "swap_peak_gb", "swap_growth_gb"):
    need(k in rep["memory"], f"missing memory.{k}")
for k in ("triangles", "watertight", "connected_components", "bbox_aspect"):
    need(k in rep["mesh"], f"missing mesh.{k}")
for f in ("stl", "glb"):
    need((out / rep["outputs"][f]).stat().st_size > 1000, f"{f} empty")
m = trimesh.load(out / rep["outputs"]["stl"])
need(len(m.faces) > 100 and m.area > 0, f"mesh empty ({len(m.faces)} faces)")
need(len(m.faces) == rep["mesh"]["triangles"], "triangle count mismatch between STL and report")
print(f"OK: {len(m.faces)} triangles, total {rep['timings_s']['total']}s, peak footprint {rep['memory']['peak_phys_footprint_gb']} GB")
PY
echo "verify.sh: PASS"
