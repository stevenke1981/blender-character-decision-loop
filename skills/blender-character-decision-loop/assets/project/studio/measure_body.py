"""SUBJECT=body python measure_body.py   Turn the full-body views and orbit video into a solid the build code can measure.

1. First yaw of every frame, from how far apart the hands are: the span of an A-pose shrinks with cos(yaw).
2. Camera: generated orbits look slightly down and have perspective, so near hands and feet sit lower. Scale, pitch, distance and
   yaw are chosen so that the solid cut from the outlines fills those outlines again. Skip this and the arms get cut away.
3. Visual hull: a block of 4 px cells, cut by the outline of every third frame.
Axes: x to his left, d forward from the turntable axis, v the row of the front view. Writes data/hull.npz and data/yaw.json.
"""
import json

import numpy as np
from PIL import Image
from scipy import ndimage

from frames import decode
from measure import VIDEO_AXIS, mask_of, monotone
from place import FLOOR, HERE, MID, PX, TOP

CELL = 4
MIDDLE = (TOP + FLOOR) / 2

def solid(m):
    """The figure alone: largest blob, without the soft shadow some models put under the shoes."""
    lab, n = ndimage.label(m); return lab == 1 + np.argmax(ndimage.sum(m, lab, range(1, n + 1))) if n else m

def span(mask):
    cols = np.where(mask.any(0))[0]; return cols[0], cols[-1]

def first_yaw(masks, scale):
    """Span of the arms per frame -> yaw. Assumes the turn starts at the front and never reverses."""
    w = ndimage.gaussian_filter1d([np.subtract(*span(m)[::-1]) / s for m, s in zip(masks, scale)], 1.5); n = len(w)
    a, b = int(np.argmin(w[:n // 2])), n // 2 + int(np.argmin(w[n // 2:])); c = a + int(np.argmax(w[a:b]))
    knots = {0: 0., a: 90., c: 180., b: 270., n - 1: 360.}
    for i in range(0, n, 5):
        lo, hi, start, sign = ((0, a, 0, 1), (a, c, 180, -1), (c, b, 180, 1), (b, n - 1, 360, -1))[np.searchsorted([a, c, b], i, 'right')]
        q = w[i] / max(w[lo], w[hi])
        if .45 < q < .93 and min(abs(i - k) for k in (0, a, c, b, n - 1)) > 3: knots[i] = start + sign * float(np.degrees(np.arccos(q)))
    xs = sorted(knots); good = [xs[0]]
    for i in xs[1:]:
        if knots[i] > knots[good[-1]]: good.append(i)
    return monotone(np.arange(n), good, [knots[i] for i in good])

def project(cam, yaw, x, d, v):
    """Video column and row of points. cam: pixels per unit, row of the figure's middle, pitch in degrees, perspective (1000 / distance)."""
    k, mid, pitch, persp = cam; a, e = np.radians(yaw), np.radians(pitch); near = d * np.cos(a) + x * np.sin(a)
    h = v - MIDDLE; z = near * np.cos(e) - h * np.sin(e); s = k / (1 - z * persp / 1000)
    return VIDEO_AXIS + (x * np.cos(a) - d * np.sin(a)) * s, mid + (h * np.cos(e) + near * np.sin(e)) * s

def block(cell):
    x = np.arange(-720, 721, cell); d = np.arange(-340, 341, cell); v = np.arange(TOP - 8, FLOOR + 9, cell)
    return x, d, v, [q.ravel().astype(np.float32) for q in np.meshgrid(v, x, d, indexing='ij')]

def carve(masks, yaw, cam, pts, allowed):
    V, X, D = pts; miss = np.zeros(len(V), np.uint8); H, W = masks[0].shape; live = np.arange(len(V))
    for m, a in zip(masks, yaw):
        c, r = project(cam, a, X[live], D[live], V[live]); c = np.rint(c).astype(int); r = np.rint(r).astype(int)
        inside = (c >= 0) & (c < W) & (r >= 0) & (r < H); inside[inside] = m[r[inside], c[inside]]
        miss[live[~inside]] += 1; live = live[miss[live] <= allowed]
    out = np.zeros(len(V), bool); out[live] = True; return out

def overlap(mask, yaw, cam, pts, keep, cell):
    """IoU of one outline with the solid seen from the same camera, on a raster as coarse as the cells."""
    q = cell * cam[0] * 1.05; V, X, D = (p[keep] for p in pts); c, r = project(cam, yaw, X, D, V); h, w = int(mask.shape[0] / q) + 1, int(mask.shape[1] / q) + 1
    seen = np.zeros((h, w), bool); seen[np.clip((r / q).astype(int), 0, h - 1), np.clip((c / q).astype(int), 0, w - 1)] = True
    gy, gx = (np.minimum(((np.arange(n) + .5) * q).astype(int), size - 1) for n, size in ((h, mask.shape[0]), (w, mask.shape[1]))); want = mask[np.ix_(gy, gx)]
    return (seen & want).sum() / (seen | want).sum()

def fit_camera(masks, yaw, start, cell=12):
    """Coordinate search over the camera, then each frame's yaw against the solid the others made. Twice."""
    pick = np.arange(0, len(masks), 10); some = masks[pick]; *_, pts = block(cell); cam = list(start); yaw = yaw.copy()
    def score(c, y): keep = carve(some, y[pick], c, pts, 1); return np.mean([overlap(m, a, c, pts, keep, cell) for m, a in zip(some, y[pick])])
    best = score(cam, yaw); print('camera start', round(float(best), 4))
    for turn in range(2):
        for step in (1., .4):
            for i, size in ((2, 2.), (3, .06), (0, .006), (1, 4.), (2, 1.)):
                for sign in (1, -1):
                    while True:
                        trial = list(cam); trial[i] += sign * size * step
                        if trial[3] < 0 or (s := score(trial, yaw)) <= best: break
                        cam, best = trial, s
        keep = carve(some, yaw[pick], cam, pts, 1); shift = []
        for m, a in zip(some, yaw[pick]):
            tries = np.arange(-12, 13, 2.); got = [overlap(m, a + t, cam, pts, keep, cell) for t in tries]; shift.append(tries[int(np.argmax(got))])
        shift = ndimage.gaussian_filter1d(np.array(shift), 1.); shift[0] = 0; new = np.maximum.accumulate(yaw + np.interp(np.arange(len(yaw)), pick, shift)); s = score(cam, new)
        if s > best: yaw, best = new, s
        print('camera', [round(float(q), 3) for q in cam], 'outline overlap', round(float(best), 4), 'largest yaw shift', round(float(abs(shift).max()), 1))
    return cam, yaw

def main():
    (HERE / 'data').mkdir(exist_ok=True); clip = decode(HERE / 'video/orbit.mp4'); masks = np.array([solid(m) for m in mask_of(clip)])
    rows = np.array([np.where(m.sum(1) > 2)[0][[0, -1]] for m in masks]); k = float(np.median(rows[:, 1] - rows[:, 0])) / (FLOOR - TOP)
    cam, yaw = fit_camera(masks, first_yaw(masks, [k] * len(masks)), (k, float(np.median(rows.mean(1))), 2., .03))
    top, bottom = (float(project(cam, 0, 0, 0, q)[1]) for q in (TOP, FLOOR))
    (HERE / 'data/yaw.json').write_text(json.dumps({'scale': cam[0], 'pitch': round(cam[2], 2), 'camera': [round(float(q), 4) for q in cam], 'top': [top] * len(masks), 'bottom': [bottom] * len(masks),
                                                    'ref_rows': [TOP, int(FLOOR)], 'yaw': [round(float(y), 2) for y in yaw]}))
    print('yaw per 20', yaw[::20].round(0).tolist())
    x, d, v, pts = block(CELL); use = range(0, len(masks), 3); hull = carve([ndimage.binary_dilation(masks[i]) for i in use], yaw[list(use)], cam, pts, 2)      # two misses allowed: one bad frame must not cut a hand off
    print('outline overlap of the fine solid', [round(float(overlap(masks[i], yaw[i], cam, pts, hull, CELL)), 3) for i in range(0, len(masks), 30)])
    np.savez_compressed(HERE / 'data/hull.npz', hull=hull.reshape(len(v), len(x), len(d)), x=x, d=d, v=v)

if __name__ == '__main__':
    main()
