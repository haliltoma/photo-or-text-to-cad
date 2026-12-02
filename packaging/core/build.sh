#!/usr/bin/env bash
# Build the frozen core: packaging/core/dist/cadai-core/  (needs uv; works on macOS, Linux, Windows git-bash).
set -euo pipefail
cd "$(dirname "$0")"
HERE=$PWD
export UV_PROJECT_ENVIRONMENT="$HERE/.venv"
PYI_VERSION=6.22.3

(cd ../../core && uv sync --frozen --no-dev --no-editable)
if [ -x "$HERE/.venv/Scripts/python.exe" ]; then PY="$HERE/.venv/Scripts/python.exe"; else PY="$HERE/.venv/bin/python"; fi
uv pip install --python "$PY" "pyinstaller==$PYI_VERSION"
"$PY" -I apply_core_patches.py   # temporary overlay, see the script

# One version source for the binary: core/pyproject.toml.
"$PY" -I - > VERSION <<'PY'
import re, pathlib
t = pathlib.Path("../../core/pyproject.toml").read_text(encoding="utf-8")
print(re.search(r'^version\s*=\s*"([^"]+)"', t, re.M).group(1))
PY

rm -rf build dist
"$PY" -m PyInstaller --noconfirm --clean --distpath dist --workpath build cadai-core.spec
du -sm dist/cadai-core | awk '{print "core bundle MB:", $1}'
