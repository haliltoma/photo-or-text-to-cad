#!/usr/bin/env bash
# Clone the MLX port of Hunyuan3D-2.1 at the commit the spike was measured with.
set -euo pipefail
cd "$(dirname "$0")"
REPO_DIR=repos/dgrauet-hy21
PIN=5fe21945b790fbb7fb28c510e89babd7b9feabe6
if [ ! -d "$REPO_DIR/.git" ]; then
  mkdir -p repos
  git clone https://github.com/dgrauet/Hunyuan3D-2.1-mlx "$REPO_DIR"
fi
git -C "$REPO_DIR" checkout --quiet "$PIN"
echo "repo ready: $REPO_DIR @ $PIN"
