#!/usr/bin/env bash
# Installs dependencies, then runs the daemon tests and the Electron end-to-end tests.
set -euo pipefail
cd "$(dirname "$0")"

echo "== daemon: install =="
(cd daemon && uv sync --quiet)

echo "== app: install =="
(cd app && pnpm install --frozen-lockfile && pnpm exec install-electron)

echo "== daemon: pytest =="
(cd daemon && uv run pytest -q)

echo "== app: typecheck + build =="
(cd app && pnpm typecheck && pnpm build)

echo "== app: Playwright (Electron) =="
mkdir -p evidence
(cd app && pnpm e2e)

echo "ALL CHECKS PASSED"
