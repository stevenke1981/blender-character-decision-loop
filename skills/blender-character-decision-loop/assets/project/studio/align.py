"""python align.py   Bring the four side stills to the framing the build code expects: top and bottom on the rows of view.json (head: crown 106, neck cut 919).

Image models never frame two pictures alike. Run this once after refs.js and before video.js. A still that already fits is left alone.
The untouched file is kept as refs/raw_<view>.png.
"""
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from measure import mask_of
from place import HERE, MID, PX, TOP, FLOOR as BOTTOM

def fit(im, centre):
    """Scale and shift so the figure spans TOP..BOTTOM; centre it on the middle column when asked (front and back only)."""
    m = mask_of(np.asarray(im)); rows = np.where(m.sum(1) > 4)[0]; t, b = int(rows[0]), int(rows[-1])
    k = (b - t) / (BOTTOM - TOP); mid = float(im.width // 2)
    if centre:
        lo, hi = m.argmax(1), m.shape[1] - 1 - m[:, ::-1].argmax(1); part = slice(t + (b - t) // 3, t + (b - t) * 2 // 3)
        mid = float(np.median((lo[part] + hi[part]) / 2))
    if im.width == PX and abs(t - TOP) < 3 and abs(b - BOTTOM) < 3 and abs(mid - MID) < 3: return None
    corner = tuple(int(c) for c in np.median(np.asarray(im)[:20, :20].reshape(-1, 3), 0))
    return im.transform((PX, PX), Image.AFFINE, (k, 0, mid - MID * k, 0, k, t - TOP * k), Image.BICUBIC, fillcolor=corner)

if __name__ == '__main__':
    refs = HERE / 'refs'
    for view in ('front', 'left', 'right', 'back'):
        path = refs / f'{view}.png'; im = Image.open(path).convert('RGB'); out = fit(im, view in ('front', 'back'))
        if out: shutil.copy(path, refs / f'raw_{view}.png'); out.save(path)
        print(view, 'aligned' if out else 'already fits')
