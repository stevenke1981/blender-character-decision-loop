"""SUBJECT=body python fit_arm.py   Move the arm joints in params.json until arms and hands fill the outlines of all reference views.

Limbs are thin, so a few pixels of wrong bone ruin the overlap while reading joints off one picture leaves their depth open.
The arm is drawn as discs along its bones into every view; the rest of the body comes from the carved solid and stays fixed.
"""
import json

import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import minimize

from compare import REFS, project, references
from headform import curve, save_params
from measure import mask_of
from place import HERE, PX, VIEW

Q = 4; MIDDLE_ROWS = (470, 1240)

def dense(points, step=7.):
    q = np.asarray(points, float); t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q[:, :3], axis=0), axis=1))]; n = int(t[-1] / step) + 2
    return np.stack([curve(np.linspace(0, t[-1], n), t, q[:, i]) for i in range(5)], -1)

def posed(p, k):
    """Arm chains after the change k: shoulder d, hem x d, elbow x v d, forearm x d, wrist x v d, hand swing sideways and forward, girth."""
    arm = p['arm']; b = np.array(arm['bones'], float); s = np.array(p['shirt']['sleeve'], float); old = b[-1, :3].copy()
    b[0, 2] += k[0]; b[1, [0, 2]] += k[1:3]; b[2, :3] += k[3:6]; b[3, [0, 2]] += k[6:8]; b[4, :3] += k[8:11]; b[:, 3:] *= 1 + k[13] / 100
    s[0, 2] += k[0]; s[1, [0, 2]] += (k[0] + k[1]) / 2 * np.array([0, 1]) + k[1] / 2 * np.array([1, 0]); s[2, [0, 2]] += k[1:3]
    u, w = np.radians(k[11]), np.radians(k[12]); turn = np.array([[np.cos(u), np.sin(u), 0], [-np.sin(u), np.cos(u), 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, np.cos(w), -np.sin(w)], [0, np.sin(w), np.cos(w)]])
    def move(c): c = np.array(c, float); c[:, :3] = (c[:, :3] - old) @ turn.T + b[-1, :3]; return c
    return b, s, move(arm['palm']), [move(f) for f in arm['fingers']]

def main():
    path = HERE / 'params.json'; p = json.loads(path.read_text(encoding='utf8')); z = np.load(HERE / 'data/hull.npz')
    V, X, D = np.meshgrid(z['v'], z['x'], z['d'], indexing='ij'); keep = z['hull'] & ((np.abs(X) < curve(V, *np.array(p['slices']['torso']['outer']).T)) | (V > 1190)); body = np.stack([X[keep], V[keep], D[keep]], -1)
    views = {}; n = PX // Q; lo, hi = (r // Q for r in MIDDLE_ROWS)
    for name, ref in references([k for k in REFS if k not in VIEW['detail_only']]).items():
        col, row = project(body, name, REFS[name][0]); fixed = np.zeros((n, n), bool); fixed[np.clip(row / Q, 0, n - 1).astype(int), np.clip(col / Q, 0, n - 1).astype(int)] = True
        views[name] = (REFS[name][0], fixed, np.asarray(Image.fromarray(mask_of(np.asarray(ref))).resize((n, n), Image.NEAREST)))
    def score(k, each=False):
        b, s, palm, fingers = posed(p, k); chains = [dense(c) for c in (b, s, palm, *fingers)]; q = np.vstack(chains); got = {}
        for name, (az, fixed, want) in views.items():
            im = Image.new('1', (n, n)); draw = ImageDraw.Draw(im); a = np.radians(az); r = np.hypot(q[:, 3] * np.cos(a), q[:, 4] * np.sin(a)) / Q
            for side in (1, -1):
                col, row = project(q[:, :3] * [side, 1, 1], name, az)
                for x, y, t in zip(col / Q, row / Q, r): draw.ellipse((x - t, y - t, x + t, y + t), fill=1)
            seen = (np.asarray(im) | fixed)[lo:hi]; w = want[lo:hi]; got[name] = (seen & w).sum() / (seen | w).sum()
        return got if each else -np.mean(list(got.values())) + 2e-5 * np.sum(np.square(k)) / len(k)
    zero = np.zeros(14); show = lambda k: {v: round(float(q), 3) for v, q in score(k, True).items()}; print('before', show(zero))
    k = minimize(score, zero, method='Powell', options={'maxfev': 1400, 'xtol': .5, 'ftol': 1e-4}, bounds=[(-60, 60)] * 11 + [(-25, 25)] * 2 + [(-15, 25)]).x
    print('after ', show(k)); print('change', k.round(1).tolist()); b, s, palm, fingers = posed(p, k); clean = lambda c: np.round(c, 1).tolist()
    p['arm'].update(bones=clean(b), palm=clean(palm), fingers=[clean(f) for f in fingers]); p['shirt']['sleeve'] = clean(s); save_params(path, p)

if __name__ == '__main__':
    main()
