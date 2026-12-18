"""python fit_light.py   Find the lights that reproduce the reference's shading. Reads lights_all.json, writes lights.json.

Light adds up: render every candidate light alone (render.py --basis), then solve for the energies whose sum is closest to the
reference, in linear light, on skin only. The band around chin and neck counts more, because that is where a wrong light looks
like a wrong shape. The 45 degree stills are left out of the solve and only reported, so they show whether the rig holds up.
"""
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import nnls

from compare import REFS, orbit_frames, references
from measure import mask_of

HERE = Path(__file__).parent; WORK = HERE / '.work/basis'; WORK.mkdir(parents=True, exist_ok=True)
rig = json.loads((HERE / 'lights_all.json').read_text()); names = ['world', *[l['name'] for l in rig['lights']]]
views = {k: a for k, (a, _) in REFS.items()}; views |= {k: a for k, a in orbit_frames().items() if min(abs(a - 120), abs(a - 240)) < 6}
chin = json.loads((HERE / 'params.json').read_text(encoding='utf8'))['jaw']['v'][0]
log = subprocess.run(['blender', '-b', 'head.blend', '--python-exit-code', '1', '-P', 'render.py', '--', str(WORK), '--basis', *[f'{k}={a}' for k, a in views.items()]], cwd=HERE, capture_output=True, text=True)
assert log.returncode == 0, log.stdout[-1500:]
linear = lambda c: np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)

def inner(m, r=5):
    for _ in range(r): m = m & np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1)
    return m

data = {}
for k, ref in references(list(views)).items():
    B = np.load(WORK / f'{k}.npy').astype(float); r = linear(np.asarray(ref.resize((512, 512), Image.BOX), float) / 255)
    flat = B[0][..., :3]; skin = lambda c, floor: (c[..., 0] > floor) & (c[..., 0] > 1.35 * c[..., 2])
    ok = inner(mask_of(np.asarray(ref))[::2, ::2] & (B[0][..., 3] > .99) & skin(r, .1) & skin(flat, .05)); ok[:200] = False
    v = np.nonzero(ok)[0] * 2; weight = 1 + 2 * np.exp(-((v - chin - 20) / 70.) ** 2)
    data[k] = (B[:, ok][..., :3], r[ok], np.sqrt(weight / len(v)))
train = [k for k in data if '45' not in k]
def solve(use):
    g = np.ones(3)
    for _ in range(12):                                    # energies, then one tint shared by every light
        A = np.concatenate([(B[use] * g * w[None, :, None]).reshape(len(use), -1) for B, _, w in (data[k] for k in train)], 1).T
        y = np.concatenate([(r * w[:, None]).ravel() for _, r, w in (data[k] for k in train)]); e = nnls(A, y)[0]
        num = sum(((np.tensordot(e, B[use], 1) * r) * (w ** 2)[:, None]).sum(0) for B, r, w in (data[k] for k in train))
        den = sum((np.tensordot(e, B[use], 1) ** 2 * (w ** 2)[:, None]).sum(0) for B, _, w in (data[k] for k in train)); g = num / den
    return e, g
use = list(range(len(names))); e, g = solve(use)
share = lambda e, use: np.array([np.mean([(B[i] * q).mean() for B, _, _ in data.values()]) for i, q in zip(use, e)])
for limit in (.02, .04, .05):                              # drop lights that hardly matter, so the rig stays small
    s = share(e, use); use = [i for i, q in zip(use, s / s.sum()) if q > limit]; e, g = solve(use)
s = share(e, use); tint = g / g.max(); e = e * g.max(); got = {names[i]: round(float(q), 4) for i, q in zip(use, e)}
print('lights', got, 'share', dict(zip(got, (s / s.sum()).round(2).tolist())), 'tint', tint.round(3).tolist())
for k, (B, r, w) in data.items():
    d = np.clip(np.tensordot(e, B[use], 1) * tint, 0, 1) ** (1 / 2.2) * 255 - r ** (1 / 2.2) * 255
    print(f'{k:8s} {"held out" if k not in train else "":9s} mean error {np.abs(d).mean():5.1f}  bias {d.mean(0).round(1).tolist()}')
fixed = lambda: [round(float(t), 3) for t in tint]
(HERE / 'lights.json').write_text(json.dumps({'world': {'color': fixed(), 'energy': got.get('world', 0)}, 'lights': [{**l, 'energy': got[l['name']], 'color': fixed()} for l in rig['lights'] if l['name'] in got]}, indent=1) + '\n', newline='\n')
