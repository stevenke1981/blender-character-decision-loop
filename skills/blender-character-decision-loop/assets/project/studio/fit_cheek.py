"""python fit_cheek.py   Solve skull.n (how square each face slice is) so cheeks and temples match the measured outline.

The front and side views fix width and depth only. The slice between them shows in three-quarter views, where a wrong n makes the
far cheek 10-20 px too narrow. Run it after changing skull.W or skull.F. Rewrites params.json.
"""
import json
from pathlib import Path

import numpy as np

from headform import Head, save_params

HERE = Path(__file__).parent; AT = (45, 50, 55, 62)       # directions between cheek and ear, in degrees

path = HERE / 'params.json'; p = json.loads(path.read_text(encoding='utf8')); s = p['skull']; az = np.radians(np.arange(91))
h = Head(p, dict(np.load(HERE / 'data/measure.npz')), json.loads((HERE / 'data/stills.json').read_text())); new = list(s['n'])
for i, v in enumerate(s['v']):
    if not 340 <= v <= 700: continue
    W, F = float(h.key('W', v)), float(h.key('F', v)); gaps = {}
    for n in np.arange(1.8, 3.4, .02):
        r = ((np.sin(az) / W) ** n + (np.cos(az) / F) ** n) ** (-1 / n)
        gaps[round(float(n), 2)] = float(np.mean([h.sym[t, v] - (r * np.cos(az - np.radians(t))).max() for t in AT]))
    new[i] = min(gaps, key=lambda n: abs(gaps[n])); print(f'row {v}: n {s["n"][i]} -> {new[i]}   gap left {gaps[new[i]]:+.1f} px')
s['n'] = new; save_params(path, p)
