"""python compare.py RENDERS OUT   Pair every render with its reference at the same scale and framing.

Writes OUT/<view>.png (reference on the left, model on the right), OUT/sheet.png and OUT/metrics.json with the
silhouette IoU and the mean colour of a few skin and hair patches. Views named fNNN are video frames.
`python compare.py --shots` prints the NAME=AZIMUTH list for render.py.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from frames import decode
from measure import VIDEO_AXIS, mask_of
from place import CROP, HERE, MID, PX, TOP, FLOOR, VIEW

BG = (170, 203, 229)
STILLS = HERE / 'data/stills.json'            # azimuth and axis column of each still, see stills.py
REFS = {k: tuple(q) for k, q in json.loads(STILLS.read_text()).items()} if STILLS.exists() else {'front': (0, MID), 'left': (90, MID), 'back': (180, MID), 'right': (270, MID)}
PATCHES = {'forehead': (512, 330), 'cheek': (400, 560), 'jaw': (370, 640), 'neck': (512, 860), 'hair': (480, 190), 'side_hair': (295, 340)} if PX == 1024 else {}      # colour samples on the front view
ORBIT = VIEW['orbit']

def orbit_frames():
    yaw = np.array(json.loads((HERE / 'data/yaw.json').read_text())['yaw'])
    return {f'f{int(np.argmin(abs(yaw - a))):03d}': float(yaw[np.argmin(abs(yaw - a))]) for a in ORBIT}

def lens(name):
    """Pitch in degrees and perspective (1000 / distance) of the camera behind a reference. Both 0 for the head."""
    path = HERE / 'data/yaw.json'; cal = json.loads(path.read_text()) if path.exists() else {}
    if 'camera' in cal and name[-1].isdigit(): return cal['camera'][2], cal['camera'][3]
    return (cal['camera'][2] if 'camera' in cal and name in ('left', 'right') else 0.), 0.          # the side stills of a body show the far shoe higher too

def project(q, name, azimuth):
    """Canvas column and row of points (x, v, d) in one reference view, turntable axis in the middle."""
    pitch, persp = lens(name); a, e = np.radians(azimuth), np.radians(pitch); mid = (TOP + FLOOR) / 2; h = q[..., 1] - mid
    near = q[..., 2] * np.cos(a) + q[..., 0] * np.sin(a); s = 1 / (1 - (near * np.cos(e) - h * np.sin(e)) * persp / 1000)
    return MID + (q[..., 0] * np.cos(a) - q[..., 2] * np.sin(a)) * s, mid + (h * np.cos(e) + near * np.sin(e)) * s

def shots(views):
    """NAME=AZIMUTH[,ELEVATION,DISTANCE] for render.py. Pictures cut from a video whose camera was measured get that camera."""
    tail = lambda pitch, persp: (f',{pitch:.2f}' if pitch or persp else '') + (f',{1000 / persp:.0f}' if persp else '')
    return ' '.join(f'{k}={a}' + tail(*lens(k)) for k, a in views.items())

def references(names):
    """Every reference on the subject's canvas with the turntable axis in the middle column."""
    cal = json.loads((HERE / 'data/yaw.json').read_text()); clip = None; out = {}
    for n in names:
        if n in REFS:
            im = Image.open(HERE / f'refs/{n}.png').convert('RGB'); dx = REFS[n][1] - MID
            out[n] = im.transform((PX, PX), Image.AFFINE, (1, 0, dx, 0, 1, 0), Image.BILINEAR, fillcolor=BG)
        elif n[0] == 'f':
            if clip is None: clip = decode(HERE / 'video/orbit.mp4')
            i = int(n[1:]); t, b = cal['top'][i], cal['bottom'][i]; a, z = cal['ref_rows']; k = (b - t) / (z - a)
            out[n] = Image.fromarray(clip[i]).transform((PX, PX), Image.AFFINE, (k, 0, VIDEO_AXIS - MID * k, 0, k, t - a * k), Image.BICUBIC, fillcolor=BG)
    return out

def main(src, dst):
    dst = Path(dst); dst.mkdir(parents=True, exist_ok=True); metrics = {}; tiles = []
    names = [p.stem for p in sorted(Path(src).glob('*.png')) if (p.stem in REFS and p.stem not in VIEW['detail_only']) or (p.stem[0] == 'f' and p.stem[1:].isdigit())]
    for name, ref in references(names).items():
        model = Image.open(Path(src) / f'{name}.png'); alpha = np.asarray(model)[..., 3] > 127
        flat = Image.new('RGB', model.size, BG); flat.paste(model, (0, 0), model)
        r = mask_of(np.asarray(ref)); r[:, :100] = r[:, PX - 100:] = False
        iou = (r & alpha).sum() / (r | alpha).sum()
        w = lambda m: m.sum(1)[TOP + 4:int(FLOOR) - 4]
        metrics[name] = {'iou': round(float(iou), 4), 'mean_row_width_error_px': round(float(np.abs(w(r) - w(alpha)).mean()), 1)}
        patch = lambda im, x, y: [int(c) for c in np.median(np.asarray(im)[y - 8:y + 8, x - 8:x + 8].reshape(-1, 3), 0)]
        if name == 'front':
            metrics['colour_ref_vs_model'] = {k: [patch(ref, *at), patch(flat, *at)] for k, at in
                PATCHES.items()}
        pair = Image.new('RGB', (2 * (CROP[2] - CROP[0]) + 20, CROP[3] - CROP[1]), 'white')
        pair.paste(ref.crop(CROP), (0, 0)); pair.paste(flat.crop(CROP), (CROP[2] - CROP[0] + 20, 0)); shrink = min(1, 1024 / pair.height); pair = pair.resize((round(pair.width * shrink), round(pair.height * shrink)), Image.LANCZOS) if shrink < 1 else pair; pair.save(dst / f'{name}.png')
        tiles.append(pair.resize((pair.width // 2, pair.height // 2), Image.LANCZOS))
    cols = 3; W, H = tiles[0].size; sheet = Image.new('RGB', (cols * (W + 12), -(-len(tiles) // cols) * (H + 12)), 'white')
    for i, t in enumerate(tiles): sheet.paste(t, (i % cols * (W + 12), i // cols * (H + 12)))
    sheet.save(dst / 'sheet.png')
    metrics['mean_iou'] = round(float(np.mean([m['iou'] for m in metrics.values() if 'iou' in m])), 4)
    (dst / 'metrics.json').write_text(json.dumps(metrics, indent=1))
    print(json.dumps(metrics))

if __name__ == '__main__':
    if sys.argv[1] == '--shots':
        print(shots({**{k: a for k, (a, _) in REFS.items()}, **orbit_frames()}))
    else:
        main(*sys.argv[1:3])
