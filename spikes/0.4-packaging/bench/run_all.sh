#!/usr/bin/env bash
cd "$(dirname "$0")/.."
for t in "pyi_int 5" "pyi_ext 5" "pyi_int_signed 5" "pyi_int_samepath 4" "pyi_int_serve 5" "pyi_int_serve_preload 5" "emb_int 5" "emb_int_pyc 5" "emb_ext 5" "emb_int_serve_preload 5"; do
  python3 bench/measure.py $t
done
echo ALLDONE
