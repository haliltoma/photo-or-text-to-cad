#!/usr/bin/env bash
# usage: t.sh <cmd...>  -> prints wall seconds (3 decimals)
s=$(python3 -c 'import time;print(time.time())')
"$@" >/dev/null 2>&1; rc=$?
e=$(python3 -c 'import time;print(time.time())')
python3 -c "print(f'{$e-$s:.2f}', 'rc=$rc')"
