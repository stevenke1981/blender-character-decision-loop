"""[SUBJECT=body] python fit_tone.py RENDERS   Correct the paint of each material by comparing lit render and reference, in linear light.

Paint and light cannot be told apart in one picture, so the light is solved first (fit_light.py) and kept. view.json tones maps a
group of colours in params.json to its sample colour; pixels that belong to the same group in both pictures give the ratio.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from compare import REFS, references
from headform import save_params
from place import HERE, VIEW

linear = lambda c: np.where(c <= .04045, c / 12.92, ((np.maximum(c, 0) + .055) / 1.055) ** 2.4)
encode = lambda c: np.where(c <= .0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - .055)
rgb = lambda s: np.array([int(s[i:i + 2], 16) for i in (1, 3, 5)]) / 255

def main(folder):
    path = HERE / 'params.json'; p = json.loads(path.read_text(encoding='utf8')); groups = VIEW['tones']; names = list(groups); seed = np.array([rgb(groups[n]['sample']) for n in names])
    chroma = lambda c: np.stack([c[..., 0] - c[..., 1], c[..., 1] - c[..., 2], .35 * c.mean(-1)], -1); pairs = {n: [] for n in names}
    for view, ref in references([k for k in REFS if k not in VIEW['detail_only']]).items():
        im = Image.open(Path(folder) / f'{view}.png').resize((512, 512), Image.BOX); m = np.asarray(im, float) / 255; r = np.asarray(ref.resize((512, 512), Image.BOX), float) / 255
        kind = lambda c: np.linalg.norm(chroma(c)[..., None, :] - chroma(seed), axis=-1).argmin(-1); same = (kind(r) == kind(m[..., :3])) & (m[..., 3] > .99); same[:int(VIEW['tone_rows'] / VIEW['px'] * 512)] = False
        for i, n in enumerate(names):
            at = same & (kind(r) == i)
            if at.sum() > 60: pairs[n].append(np.median(linear(r[at]), 0) / np.median(linear(m[at][:, :3]), 0))
    for n in names:
        if not pairs[n]: print(n, 'not seen'); continue
        k = np.median(pairs[n], 0); print(f'{n:9s} reference / model {k.round(2).tolist()}  views {len(pairs[n])}')
        for key in groups[n]['colours']:
            if 'base' in p and key in ('skin', 'skin_shade', 'nail'):
                continue  # A clothing pass must not invalidate the saved mannequin.
            p['color'][key] = '#%02X%02X%02X' % tuple(int(round(255 * q)) for q in np.clip(encode(linear(rgb(p['color'][key])) * k), 0, 1))
    save_params(path, p); print(p['color'])

if __name__ == '__main__':
    main(sys.argv[1])
