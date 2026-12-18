"""python fit_cut.py   Solve neck_cut.v (row of the neck's lower edge per azimuth) from the outline in every compared view.

A slanted cut looks different in each view, so reading it off one still gives a faceted edge. The outline never shows the
rear middle, so first read its row in the back still with grid.py and put it in neck_cut.back_edge. Rewrites params.json.
"""
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from compare import REFS, orbit_frames, references
from headform import Head, curve, save_params
from measure import mask_of

HERE = Path(__file__).parent; KNOTS = [0, 15, 30, 45, 60, 75, 90, 110, 130, 150, 165, 180]

path = HERE / 'params.json'; p = json.loads(path.read_text(encoding='utf8'))
h = Head(p, dict(np.load(HERE / 'data/measure.npz')), json.loads((HERE / 'data/stills.json').read_text()))
views = {**{k: a for k, (a, _) in REFS.items() if '45' not in k}, **orbit_frames()}; th = np.arange(0, 360, 1.5); ta = np.radians(th); side = np.abs((th + 180) % 360 - 180)
r = h.neck(th, np.full(th.shape, 880.)); x, d = r * np.sin(ta), r * np.cos(ta); seen = {}
for name, ref in references(list(views)).items():
    m = mask_of(np.asarray(ref)); a = np.radians(views[name]); c = x * np.cos(a) - d * np.sin(a)
    cols = np.arange(int(c.min()) + 7, int(c.max()) - 6, 4)                    # skip the rounded corners
    low = np.array([np.where(m[700:960, 512 + q])[0].max() + 700 if m[700:960, 512 + q].any() else np.nan for q in cols]); ok = np.isfinite(low)
    near = np.abs(c[None] - cols[ok][:, None]) < 3
    seen[name] = (near, low[ok])
start = np.interp(KNOTS, p['neck_cut']['az'], p['neck_cut']['v'])

def miss(v, each=False):
    row = curve(side, KNOTS, v); out = {k: np.where(near, row[None], -1e3).max(1) - low for k, (near, low) in seen.items()}
    return out if each else np.concatenate([*out.values(), np.diff(v, 2) * 1.5, [(v[-1] - p['neck_cut']['back_edge']) * 30]])

best = least_squares(miss, start, loss='soft_l1', f_scale=2).x
for tag, v in (('before', start), ('after', best)): print(tag, {k: round(float(np.abs(e).mean()), 1) for k, e in miss(v, True).items()})
p['neck_cut'] = {**p['neck_cut'], 'az': KNOTS, 'v': [round(float(q), 1) for q in best]}; save_params(path, p); print(p['neck_cut'])
