#!/usr/bin/env bash
# End-to-end check: clean build -> run packaged binary -> compare STL volume with the
# analytic value -> hit the --serve health endpoint. Exit 0 only if everything holds.
# VERIFY_EMBEDDED=1 also builds and checks the embedded-python variant.
set -euo pipefail
cd "$(dirname "$0")"

BUILD_EMBEDDED=${VERIFY_EMBEDDED:-0} ./build.sh
BIN=dist/cadai-core/cadai-core
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"; [ -n "${SRV:-}" ] && kill "$SRV" 2>/dev/null || true' EXIT

echo "== export run"
"$BIN" --out "$OUT" > "$OUT/stdout.json"

# Independent check: re-read the STL with the build venv's trimesh, analytic volume computed here.
.venv/bin/python - "$OUT" <<'PY'
import json, math, sys, zipfile
from pathlib import Path
import trimesh
out = Path(sys.argv[1])
L, W, H, R, D = 40.0, 30.0, 20.0, 3.0, 10.0   # keep in sync with cadai_core_spike/cli.py
expected = (L * W - (4 - math.pi) * R**2) * H - math.pi * (D / 2) ** 2 * H
mesh = trimesh.load(out / "part.stl")
vol = float(mesh.volume)
rel = abs(vol - expected) / expected
print(f"STL volume {vol:.3f} mm3, analytic {expected:.3f} mm3, rel.err {rel:.2e}, watertight={mesh.is_watertight}")
assert mesh.is_watertight, "STL not watertight"
assert rel < 1e-3, "volume mismatch"
res = json.loads((out / "stdout.json").read_text())
assert abs(res["volume_mm3"] - vol) < 1e-6, "binary-reported volume differs from STL re-read"
assert (out / "part.step").read_text(errors="ignore").startswith("ISO-10303-21"), "STEP header"
assert "3D/3dmodel.model" in zipfile.ZipFile(out / "part.3mf").namelist(), "3MF content"
print("exports OK:", {p.name: p.stat().st_size for p in out.glob("part.*")})
PY

echo "== serve health"
"$BIN" --serve > "$OUT/serve.log" &
SRV=$!
for _ in $(seq 1 100); do grep -q listening "$OUT/serve.log" 2>/dev/null && break; sleep 0.2; done
PORT=$(.venv/bin/python -c "import json,sys;print(json.loads(open('$OUT/serve.log').readline())['port'])")
BODY=$(curl -fsS --max-time 5 "http://127.0.0.1:$PORT/health")
echo "GET /health -> $BODY"
echo "$BODY" | grep -q '"status": "ok"'
kill "$SRV"; wait "$SRV" 2>/dev/null || true; SRV=

if [ "${VERIFY_EMBEDDED:-0}" = 1 ]; then
  echo "== embedded variant"
  embedded/python/bin/python3.12 -m cadai_core_spike --out "$OUT/emb" >/dev/null
  cmp "$OUT/part.stl" "$OUT/emb/part.stl" && echo "embedded STL identical to frozen STL"
fi
echo "VERIFY OK"
