#!/usr/bin/env bash
# Runs everything: unit tests, install of the newest stable OrcaSlicer (cached), smoke test on it,
# negative control on the known-bad 2.4.2, activation gate, and a real slice.
# Network steps use the on-disk cache under .cache/ and slicers/downloads/ when present.
set -euo pipefail
cd "$(dirname "$0")"
BAD_APP="${ORCA_BAD_APP:-}"
export ORCA_BAD_APP="$BAD_APP"
step() { printf '\n=== %s ===\n' "$*"; }

[ -d "$BAD_APP" ] || { echo "FAIL: known-bad OrcaSlicer 2.4.2 not found at $BAD_APP (negative control is mandatory)"; exit 1; }

step "uv sync"
uv sync -q

step "check (newest stable release for this platform)"
uv run slicer_manager check

step "install latest (verified download, cached)"
uv run slicer_manager install latest >/dev/null
NEW="$(uv run python -c 'from slicer_manager import github; print(github.latest_stable().version)')"
echo "installed: $NEW"

step "smoke on $NEW (must PASS)"
uv run slicer_manager smoke "$NEW"

step "smoke on known-bad 2.4.2 (must FAIL, exit code 0 slice notwithstanding)"
if uv run slicer_manager smoke "$BAD_APP"; then
  echo "FAIL: smoke test passed on the known-bad 2.4.2; the test is too weak"; exit 1
fi
echo "OK: 2.4.2 rejected as expected"

step "activate $NEW, then try to activate 2.4.2 (active must stay $NEW)"
uv run slicer_manager activate "$NEW"
if uv run slicer_manager activate "$BAD_APP"; then echo "FAIL: 2.4.2 was activated"; exit 1; fi
ACTIVE="$(uv run python -c 'from slicer_manager import state; print(state.load()["active"]["version"])')"
[ "$ACTIVE" = "$NEW" ] || { echo "FAIL: active is $ACTIVE, expected $NEW"; exit 1; }
echo "OK: active still $ACTIVE"

step "pytest"
uv run pytest -q

echo
echo "VERIFY OK"
