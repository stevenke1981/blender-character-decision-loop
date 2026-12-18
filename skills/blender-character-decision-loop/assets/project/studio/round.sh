#!/usr/bin/env bash
# [SUBJECT=body] bash round.sh NN [--no-judge]   One correction round: build, light, render every view in colour and in clay, compare the whole head and the enlarged features, ask Decision 2. Results go to rounds/NN.
set -eo pipefail
cd "$(dirname "$0")"
py=.venv/Scripts/python.exe; [ -x "$py" ] || py=.venv/bin/python
n=${1:?usage: bash round.sh NN [--no-judge]}; home=${SUBJECT:-.}; blend=${SUBJECT:+$SUBJECT/}${SUBJECT:-head}.blend; out=$home/rounds/$n; work=.work/${SUBJECT:+$SUBJECT-}$n; rm -rf "$work"; mkdir -p "$out" "$work"
bash run.sh "$work/render" $("$py" compare.py --shots | tr -d '\r') > "$work/mesh.txt"
blender -b "$blend" --python-exit-code 1 -P render.py -- "$work/render/clay" --clay $("$py" compare.py --shots | tr -d '\r' | tr ' ' '\n' | grep -v '^f[0-9]') > "$work/clay.log" 2>&1 || { tail -20 "$work/clay.log"; exit 1; }
"$py" compare.py "$work/render" "$work/pairs"
"$py" closeup.py "$work/render" "$work/closeup"
mkdir -p "$out/closeup"; rm -f "$out"/closeup/*.jpg
cp "$work/pairs/sheet.png" "$work/pairs/metrics.json" "$home/params.json" "$out/"
cp "$work"/closeup/*.jpg "$work/closeup/closeup.json" "$out/closeup/"
if [ "$2" != --no-judge ]; then
  node judge.js "$work/pairs" "$out/judge.json" & whole=$!
  node judge.js "$work/closeup/pairs" "$out/closeup/judge.json" > "$work/closeup_judge.txt" & close=$!
  wait $whole; wait $close; cat "$work/closeup_judge.txt"
fi
