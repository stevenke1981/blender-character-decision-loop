"""python stills.py   Find the true azimuth and axis column of the side stills, and cut the two 45 degree views out of the video.

Writes data/stills.json, refs/left45.png and refs/right45.png. With top and bottom that makes eight reference views. A body gets left135 and right135 instead of top and bottom, and
front0 and back180, because the arms of the orbit rarely hang exactly as in the stills. If the printed overlap of a still is low,
name it in view.json detail_only: it then serves close-ups away from the arms, and the whole figure is judged on one pose.

Image models rarely draw an exact 90 degree profile. Each still is matched against the neighbouring video frames
(whose yaw is measured), allowing a sideways shift, and takes over the yaw of the best match.
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image

from compare import references
from measure import mask_of

from place import HERE, MID, PX

small = lambda im: np.asarray(im.resize((256, 256), Image.BOX), float)

def main():
    yaw = np.array(json.loads((HERE / 'data/yaw.json').read_text())['yaw']); out = {'front': [0.0, MID], 'back': [180.0, MID]}
    for name, centre in (('left', 90), ('right', 270)):
        near = [int(i) for i in np.where(abs(yaw - centre) < 32)[0]]
        still = small(Image.open(HERE / f'refs/{name}.png').convert('RGB')); refs = references([f'f{i:03d}' for i in near]); rows = []
        for i in near:
            b = small(refs[f'f{i:03d}'])
            cost, shift = min((float(np.abs(np.roll(still, -s, 1) - b)[26:230, 36:220].mean()), s) for s in range(-18, 19))
            rows.append((cost, i, shift))
        cost, i, shift = min(rows)
        out[name] = [round(float(yaw[i]), 1), MID + PX / 256 * shift]
        print(name, 'matches frame', i, 'azimuth', out[name][0], 'axis column', out[name][1], 'colour error', round(cost, 2))
    quarter = [('left45', 45), ('right45', 315)] + ([] if (HERE / 'refs/top.png').exists() else [('left135', 135), ('right135', 225), ('front0', 0), ('back180', 180)])      # a body has no top and bottom view; eight views around it instead
    for name, angle in quarter:
        i = int(np.argmin(abs(yaw - angle))); references([f'f{i:03d}'])[f'f{i:03d}'].save(HERE / f'refs/{name}.png'); out[name] = [round(float(yaw[i]), 1), MID]
        print(name, 'is frame', i, 'azimuth', out[name][0])
    (HERE / 'data/stills.json').write_text(json.dumps(out))
    for still, frame in (('front', 'front0'), ('back', 'back180')):
        if frame in out:
            a, b = (mask_of(np.asarray(Image.open(HERE / f'refs/{n}.png').convert('RGB'))) for n in (still, frame)); print(still, 'and', frame, 'outline overlap', round(float((a & b).sum() / (a | b).sum()), 3))

if __name__ == '__main__':
    main()
