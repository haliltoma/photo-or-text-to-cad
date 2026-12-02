#!/usr/bin/env bash
# Run one generation under /usr/bin/time -l with a background vm_stat / memory_pressure sampler.
# usage: ./run_measured.sh <image> <name> [extra generate.py args...]
# Only one generation at a time (refuses to start if another generate.py is running).
set -uo pipefail
cd "$(dirname "$0")"
IMG="$1"; NAME="$2"; shift 2
export HF_HOME="$PWD/hf-cache" UV_CACHE_DIR="$PWD/hf-cache/uv-cache"
if pgrep -f "python[0-9.]* generate\.py --image" >/dev/null; then echo "another generation is running; refusing"; exit 2; fi
mkdir -p results/logs
LOG="results/logs/$NAME"
( while true; do
    { date +%H:%M:%S; vm_stat | head -12 | tr '\n' ' '; sysctl -n vm.swapusage; memory_pressure | tail -1; } >> "$LOG.vmstat.log" 2>&1
    sleep 5
  done ) &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null' EXIT
/usr/bin/time -l uv run python generate.py --image "$IMG" --out results --name "$NAME" --sheet "$@" \
  > "$LOG.stdout.log" 2> "$LOG.time.txt"
RC=$?
# fold /usr/bin/time -l numbers into the JSON report
python3 - "$NAME" <<'PY'
import json, re, sys
n = sys.argv[1]
t = open(f"results/logs/{n}.time.txt").read()
def g(pat):
    m = re.search(pat, t); return int(m.group(1)) if m else None
rep_p = f"results/{n}.json"
try:
    rep = json.load(open(rep_p))
except Exception:
    rep = {"name": n, "status": "no-report"}
rep["time_l"] = {
    "max_resident_set_gb": round(g(r"(\d+)\s+maximum resident set size") / 1024**3, 2) if g(r"(\d+)\s+maximum resident set size") else None,
    "peak_memory_footprint_gb": round(g(r"(\d+)\s+peak memory footprint") / 1024**3, 2) if g(r"(\d+)\s+peak memory footprint") else None,
    "page_reclaims": g(r"(\d+)\s+page reclaims"), "page_faults": g(r"(\d+)\s+page faults"), "swaps": g(r"(\d+)\s+swaps"),
    "real_s": float(m.group(1)) if (m := re.search(r"([\d.]+)\s+real", t)) else None,
}
json.dump(rep, open(rep_p, "w"), indent=2)
print(json.dumps(rep["time_l"]))
PY
exit $RC
