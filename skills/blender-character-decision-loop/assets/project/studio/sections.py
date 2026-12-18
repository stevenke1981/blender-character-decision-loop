"""SUBJECT=body python sections.py   Read ring radii for torso, legs and shoes out of data/hull.npz. Writes data/sections.npz.

Each part is a stack of horizontal slices described by radii around a centre line, the same on both sides of the body.
Arms and hands are too thin for an outline hull; build_body.py makes them from the bones in params.json.
"""
import json

import numpy as np
from scipy import ndimage

from headform import curve
from place import HERE

AZ = np.arange(0, 360, 4)                      # 0 forward, 90 to his left

def main():
    p = json.loads((HERE / 'params.json').read_text(encoding='utf8')); z = np.load(HERE / 'data/hull.npz'); x, d, v = z['x'], z['d'], z['v']; cell = x[1] - x[0]
    hull = z['hull'].astype(np.float32); hull = (hull + hull[:, ::-1]) / 2; solid = ndimage.gaussian_filter(hull, (1.5, .8, .8)); out = {}
    at = lambda row, X, D: ndimage.map_coordinates(solid, [(row - v[0]) / cell, (X - x[0]) / cell, (D - d[0]) / cell], order=1)
    reach = np.arange(0, 340, 2.)
    for name, part in p['slices'].items():
        rows = np.arange(part['rows'][0], part['rows'][1] + 1, 6.); cx, cd = (curve(rows, *np.array(part[k]).T) for k in ('x', 'd')); R = np.zeros((len(rows), len(AZ)))
        a = np.radians(AZ)[:, None]; X, D = np.sin(a) * reach, np.cos(a) * reach
        for i, row in enumerate(rows):
            px, pd = cx[i] + X, cd[i] + D; full = at(np.full(px.shape, row), px, pd)
            full[(px > curve(row, *np.array(part['outer']).T)) | (px < part['inner'])] = 0 if 'arms' not in part else -1        # stop at the next part
            if 'arms' in part: full[np.abs(px) > curve(row, *np.array(part['outer']).T)] = 0
            gone = full < .5; R[i] = np.where(gone.any(1), reach[gone.argmax(1)], reach[-1])
        if 'hold' in part: R[rows > part['hold']] = R[rows <= part['hold']][-1]      # below this row another part gets in the way
        R = ndimage.gaussian_filter1d(R, part['smooth'], 0, mode='nearest'); R = ndimage.gaussian_filter1d(R, 1.2, 1, mode='wrap')
        if part['inner'] < 0: R = (R + R[:, (-np.arange(len(AZ))) % len(AZ)]) / 2
        out |= {name + '_rows': rows, name + '_R': R, name + '_x': cx, name + '_d': cd}; print(name, R.shape, 'radius', R.min().round(), R.max().round())
    np.savez_compressed(HERE / 'data/sections.npz', az=AZ, **out)

if __name__ == '__main__':
    main()
