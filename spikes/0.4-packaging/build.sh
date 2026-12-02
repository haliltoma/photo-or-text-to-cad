#!/usr/bin/env bash
# Reproducible build of both distribution variants. Everything stays in this folder.
#   dist/cadai-core/        PyInstaller --onedir
#   embedded/               uv-created relocatable venv (managed python + wheels copied in)
set -euo pipefail
cd "$(dirname "$0")"
export UV_PYTHON_INSTALL_DIR="$PWD/.uv-python" UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.uv-cache}"

rm -rf build dist .venv
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e . pyinstaller==6.22.3

.venv/bin/pyinstaller --noconfirm --clean --onedir --name cadai-core \
  --collect-all lib3mf --collect-all build123d \
  --paths src entry.py >build.log 2>&1 || { tail -30 build.log; exit 1; }
test -x dist/cadai-core/cadai-core
du -sm dist/cadai-core | awk '{print "pyinstaller onedir MB:", $1}'

if [ "${BUILD_EMBEDDED:-1}" = 1 ]; then
  rm -rf embedded
  mkdir embedded
  PYDIR=$(uv python find 3.12 --managed-python)
  PYROOT=$(cd "$(dirname "$PYDIR")/.." && pwd)
  cp -R "$PYROOT" embedded/python
  uv pip install --python embedded/python/bin/python3.12 --break-system-packages \
     --no-cache --link-mode=copy . >embedded.log 2>&1 || { tail -20 embedded.log; exit 1; }
  rm -f embedded/python/EXTERNALLY-MANAGED embedded/python/lib/python3.12/EXTERNALLY-MANAGED
  du -sm embedded | awk '{print "embedded MB:", $1}'
fi
