"""python tones.py RENDERS [X,V ...]   Colour at matching points of the front view: reference, model, difference (RGB).

Without points it samples the landmarks in params.json. X is the column minus 512, V the row.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from compare import BG, references

HERE = Path(__file__).parent

def landmarks(p):
    e, n, m = p['eye'], p['nose'], p['mouth']; mid = e['x'] + 8; low = m['v'] + m['lower'][0][1]
    row = lambda pts, x: float(np.interp(x, *np.array(pts, float).T))
    return {'upper lip': (24, m['v'] - 7), 'lower lip': (20, m['v'] + 12), 'below lip': (0, low + 8), 'chin': (0, low + 37), 'philtrum': (0, m['philtrum'][1]),
            'nose bridge': (0, e['v'] + 38), 'nose side': (30, e['v'] + 38), 'nose tip': (0, n['alar'][1] - 13), 'nose wing': (n['alar'][0] + 3, n['alar'][1] - 3),
            'lid': (mid, (row(e['fold'], mid) + row(e['lash'], mid)) / 2), 'inner socket': (50, e['v'] - 32), 'under eye': (mid, row(e['lower'], mid) + 18),
            'iris': (mid, e['v'] + 17), 'cheek': (110, m['v'] - 75), 'jaw': (120, m['v'] + 45), 'forehead': (0, 330)}

def main(folder, points):
    spots = {q: tuple(map(float, q.split(','))) for q in points} or landmarks(json.loads((HERE / 'params.json').read_text(encoding='utf8')))
    im = Image.open(Path(folder) / 'front.png'); flat = Image.new('RGB', im.size, BG); flat.paste(im, (0, 0), im)
    ref, model = (np.asarray(q).astype(int) for q in (references(['front'])['front'], flat))
    for name, (x, v) in spots.items():
        a, b = (np.median(q[int(v) - 2:int(v) + 3, int(512 + x) - 2:int(512 + x) + 3].reshape(-1, 3), 0).astype(int) for q in (ref, model))
        print(f'{name:14s} reference {str(a):15s} model {str(b):15s} difference {b - a}')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])
