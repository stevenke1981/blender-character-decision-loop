#!/usr/bin/env bash
# [SUBJECT=body] bash run.sh OUTDIR NAME=AZIMUTH[,ELEVATION]...   Build the model, then render the given views.
set -eo pipefail
cd "$(dirname "$0")"
out=$1; shift; name=${SUBJECT:-head}; blend=${SUBJECT:+$SUBJECT/}$name.blend
log=$(mktemp)
trap 'rm -f "$log"' EXIT
blender -b --factory-startup --python-exit-code 1 -P "build_$name.py" -- --save "$blend" >"$log" 2>&1 || { tail -30 "$log"; exit 1; }
grep MESH "$log"
blender -b "$blend" --python-exit-code 1 -P render.py -- "$out" "$@" >"$log" 2>&1 || { tail -30 "$log"; exit 1; }
