#!/usr/bin/env bash
# bash trial.sh NAME=PARAMS.json ...   Judge parameter variants side by side without touching head.blend or rounds/.
# Blender runs one variant at a time (one GPU). Judging runs in parallel.
set -eo pipefail
cd "$(dirname "$0")"
py=.venv/Scripts/python.exe; [ -x "$py" ] || py=.venv/bin/python
shots=$("$py" compare.py --shots | tr -d '\r')
for item in "$@"; do
  name=${item%%=*}; [ -n "$name" ] && [ "$name" != "$item" ] || { echo "usage: bash trial.sh NAME=PARAMS.json ..." >&2; exit 2; }
  work=.work/trial_$name; rm -rf "$work"; mkdir -p "$work"
  blender -b --factory-startup --python-exit-code 1 -P build_head.py -- --params "${item#*=}" --save "$work/head.blend" > "$work/log" 2>&1 || { tail -20 "$work/log"; exit 1; }
  blender -b "$work/head.blend" --python-exit-code 1 -P render.py -- "$work/render" $shots > "$work/log" 2>&1 || { tail -20 "$work/log"; exit 1; }
  { "$py" compare.py "$work/render" "$work/pairs" > "$work/metrics.txt" && node judge.js "$work/pairs" "$work/judge.json" > /dev/null; } &
  { "$py" closeup.py "$work/render" "$work/closeup" > "$work/closeup.txt" && node judge.js "$work/closeup/pairs" "$work/closeup/judge.json" > /dev/null; } &
done
wait
for item in "$@"; do
  name=${item%%=*}
  node -e 'const r=p=>JSON.parse(require("fs").readFileSync(p));const d=process.argv[1];console.log(process.argv[2],"iou",r(d+"/pairs/metrics.json").mean_iou,JSON.stringify(r(d+"/judge.json").summary.parts),"\n  close-ups",JSON.stringify(r(d+"/closeup/judge.json").summary.parts))' ".work/trial_$name" "$name"
done
