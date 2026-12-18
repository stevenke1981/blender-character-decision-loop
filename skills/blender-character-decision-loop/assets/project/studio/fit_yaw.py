"""python fit_yaw.py TURNTABLE_DIR   Refine the per-frame yaw by matching video frames to model renders.

TURNTABLE_DIR holds tNNN.png renders every few degrees (see run.sh, names t000=0 t005=5 ...).
Writes data/yaw_fit.json, which measure.py prefers over its first estimate. Rerun measure.py afterwards.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d

from compare import BG, references

from place import HERE
size = (128, 128)

def small(im): return np.asarray(im.resize(size, Image.BOX), float)[12:118]

def main(folder):
    cal = json.loads((HERE / 'data/yaw.json').read_text()); first = np.array(cal['yaw'])
    shots = sorted(Path(folder).glob('t*.png')); az = np.array([float(p.stem[1:]) for p in shots]); bank = []
    for p in shots:
        im = Image.open(p); flat = Image.new('RGB', im.size, BG); flat.paste(im, (0, 0), im); bank.append(small(flat))
    bank = np.array(bank)
    frames = list(range(0, len(first), 3)); refs = references([f'f{i:03d}' for i in frames]); got = []
    for i in frames:
        cost = np.abs(bank - small(refs[f'f{i:03d}'])).mean((1, 2, 3)); near = np.abs((az - first[i] + 180) % 360 - 180) < 28
        k = int(np.argmin(np.where(near, cost, 1e9))); a, b, c = cost[k - 1], cost[k], cost[(k + 1) % len(cost)]
        step = az[1] - az[0]; off = np.clip(.5 * (a - c) / (a - 2 * b + c + 1e-9), -.5, .5)
        got.append(first[i] + ((az[k] + off * step - first[i] + 180) % 360 - 180))
    got = np.array(got); got[0] = 0
    delta = gaussian_filter1d(got - first[frames], 1.6); yaw = np.interp(np.arange(len(first)), frames, first[frames] + delta)
    yaw = np.maximum.accumulate(yaw); yaw[0] = 0
    (HERE / 'data/yaw_fit.json').write_text(json.dumps({'yaw': [round(float(y), 2) for y in yaw]}))
    print('shift per 15 frames', [round(float(q), 1) for q in (yaw - first)[::15]])

if __name__ == '__main__':
    main(sys.argv[1])
