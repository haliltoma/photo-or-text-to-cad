#!/usr/bin/env bash
# Sequentially run the three spike inputs (one generation at a time) with the measured settings.
cd "$(dirname "$0")"
STEPS="${STEPS:-30}"; OCTREE="${OCTREE:-256}"
./run_measured.sh inputs/banana.png  banana  --steps "$STEPS" --octree "$OCTREE" --timeout-s 2400
./run_measured.sh inputs/figure.png  figure  --steps "$STEPS" --octree "$OCTREE" --timeout-s 2400
./run_measured.sh inputs/bracket.jpg bracket --steps "$STEPS" --octree "$OCTREE" --timeout-s 2400
