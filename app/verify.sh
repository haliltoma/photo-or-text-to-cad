#!/usr/bin/env bash
# Installs dependencies, then type-checks, lints, runs unit/component tests and the Electron end-to-end tests.
# Exits 0 only when everything passes. Needs core/.venv (cd ../core && uv sync) for the contract-freshness test.
set -euo pipefail
cd "$(dirname "$0")"

echo "== install =="
pnpm install --frozen-lockfile
pnpm exec install-electron

[ -x ../core/.venv/bin/python ] || { echo "core/.venv missing: the triangle e2e needs the real daemon and MCP server; run 'uv sync' in ../core" >&2; exit 1; }
../core/.venv/bin/python -c "import cadai_core.mcp, mcp" 2>/dev/null || { echo "core/.venv has no cadai_core/mcp: run 'uv sync' in ../core" >&2; exit 1; }

echo "== typecheck =="
pnpm typecheck
echo "== lint =="
pnpm lint
echo "== unit + component (vitest) =="
pnpm test
echo "== end-to-end (Playwright + Electron + mock daemon) =="
mkdir -p evidence
pnpm e2e

echo "== triangle: Electron + real daemon + real MCP server (S1-S9) =="
# Needs core/.venv (checked above): the MCP driver runs on its python, the daemon too.
pnpm e2e:triangle

# No process may outlive the run (Electron, mock daemon, real daemons, MCP servers).
if pgrep -f "tests/mock-daemon/server.mjs" >/dev/null; then
  echo "leftover mock daemon process" >&2
  exit 1
fi
# Daemons and MCP servers of the e2e runs all live on cadai-*-data-* temp dirs.
if ps -axo command= | grep -E "cadai_core\.(daemon|mcp).*cadai-(tri|real)-" | grep -v grep >/dev/null; then
  echo "leftover cadai daemon / MCP process" >&2
  exit 1
fi
echo "ALL CHECKS PASSED"
