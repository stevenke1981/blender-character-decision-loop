"""Turn the reference views and the orbit video into numbers the Blender build can use.

Units are "reference pixels": v is the row in the 1024 px front/left views, x = column - 512 in the front view,
depth is measured forward from the turntable axis. Azimuth 0 is the front, 90 the character's left.
Writes data/measure.npz and data/yaw.json.
"""
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage
from frames import decode

VIDEO_AXIS = 640.5
mask_of = lambda im: (im[..., 0].astype(np.int16) - im[..., 2]) > -22

def is_hair(rgb):
    """Brown hair is dark and weakly saturated. Shadowed skin is dark but strongly orange."""
    warm = rgb[..., 0] - rgb[..., 2]
    return (warm > 0) & (warm < 58) & (rgb.mean(-1) < 165)

def extents(mask):
    """Left and right silhouette edge per row, NaN where empty."""
    n = mask.shape[1]
    has = mask.sum(1) > 3
    lo = np.where(has, mask.argmax(1), np.nan).astype(float)
    hi = np.where(has, n - 1 - mask[:, ::-1].argmax(1), np.nan).astype(float)
    return lo, hi

def monotone(x, xp, fp):
    """PCHIP interpolation (Fritsch-Carlson) so yaw never runs backwards."""
    xp, fp = np.asarray(xp, float), np.asarray(fp, float)
    h, d = np.diff(xp), np.diff(fp) / np.diff(xp)
    m = np.r_[d[0], [0 if a * b <= 0 else 2 * a * b / (a + b) for a, b in zip(d, d[1:])], d[-1]]
    i = np.clip(np.searchsorted(xp, x) - 1, 0, len(h) - 1)
    t = (x - xp[i]) / h[i]
    return ((1 + 2 * t) * (1 - t) ** 2 * fp[i] + t * (1 - t) ** 2 * h[i] * m[i]
            + t * t * (3 - 2 * t) * fp[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])

def main():
    here = Path(__file__).parent
    refs = {v: np.asarray(Image.open(here / f'refs/{v}.png').convert('RGB')) for v in ('front', 'left', 'right', 'back')}
    edge = {v: np.stack(extents(mask_of(im))) for v, im in refs.items()}
    clip = decode(here / 'video/orbit.mp4')
    masks = mask_of(clip)
    rows = [np.where(m.sum(1) > 4)[0][[0, -1]] for m in masks]
    ref_rows = np.where(~np.isnan(edge['front'][0]))[0][[0, -1]]
    scale = np.mean([b - t for t, b in rows]) / (ref_rows[1] - ref_rows[0])
    V = np.arange(1024)
    lo, hi = [], []
    for m, (t, b) in zip(masks, rows):
        l, r = extents(m)
        y = t + (V - ref_rows[0]) * (b - t) / (ref_rows[1] - ref_rows[0])
        pick = lambda a: np.interp(y, np.arange(len(a)), np.nan_to_num(a, nan=VIDEO_AXIS), left=VIDEO_AXIS, right=VIDEO_AXIS)
        lo.append((pick(l) - VIDEO_AXIS) / scale); hi.append((pick(r) - VIDEO_AXIS) / scale)
    lo, hi = np.array(lo), np.array(hi)

    fitted = here / 'data/yaw_fit.json'
    if fitted.exists():
        yaw = np.array(json.loads(fitted.read_text())['yaw'])
    else:
        # The nose tip traces R*sin(yaw); use it where the tip is the outline, and the profile extremes as anchors.
        nose = slice(540, 575)
        left, right = -lo[:, nose].min(1), hi[:, nose].max(1)
        a, b = int(np.median(np.where(left > left.max() - .8)[0])), int(np.median(np.where(right > right.max() - .8)[0]))
        knots = {0: 0.0, a: 90.0, b: 270.0, len(clip) - 1: 360.0}
        for i in range(0, len(clip), 6):
            for side, peak, at in ((left, a, 90), (right, b, 270)):
                q = side[i] / side.max()
                if abs(i - peak) > 5 and .80 < q < .985 and abs(i - peak) < 40:
                    knots[i] = at + np.sign(i - peak) * np.degrees(np.arccos(q))
        mid = range(a + 25, b - 15)
        knots[min(mid, key=lambda i: abs(hi[i, 460:540].mean() + lo[i, 460:540].mean()))] = 180.0
        xs = sorted(knots)
        yaw = monotone(np.arange(len(clip)), xs, [knots[i] for i in xs])
        print('yaw knots', {i: round(knots[i], 1) for i in xs})

    # Support function of each horizontal slice, resampled to whole degrees.
    # Yaw p: the viewer stands at azimuth p (0 = front, 90 = character's left). Image right is azimuth p + 90.
    ang = np.r_[yaw + 90, yaw - 90] % 360
    sup = np.r_[hi, -lo]
    order = np.argsort(ang); ang, sup = ang[order], sup[order]
    grid = np.arange(360)
    H = np.empty((360, 1024))
    for d in grid:
        w = np.exp(-(((ang - d + 180) % 360 - 180) / 1.5) ** 2) + 1e-12
        H[d] = (w[:, None] * sup).sum(0) / w.sum()

    # True profile: forward reach per row, seen from both sides.
    profile = np.mean([-lo[np.abs(yaw - 90) < 3].mean(0), hi[np.abs(yaw - 270) < 3].mean(0)], 0)

    # Cylindrical unwrap: for each azimuth read the central column of the frame that faces it.
    unwrap = np.zeros((1024, 720, 3), np.uint8)
    for k in range(720):
        i = int(np.argmin(abs((yaw - k / 2 + 180) % 360 - 180)))
        t, b = rows[i]
        y = np.clip(t + (V - ref_rows[0]) * (b - t) / (ref_rows[1] - ref_rows[0]), 0, 719).astype(int)
        unwrap[:, k] = clip[i][y, int(VIDEO_AXIS)]
    # Hair region on the unwrap, as a signed distance in reference pixels (positive inside).
    wide = Image.fromarray(unwrap).resize((1440, 1024), Image.BILINEAR)
    rgb = np.tile(np.asarray(wide, float), (1, 3, 1))
    hair = is_hair(rgb) & (np.arange(1024)[:, None] < 700) & (np.arange(1024)[:, None] > ref_rows[0])
    hair = np.asarray(Image.fromarray((hair * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(5))) > 127
    label, _ = ndimage.label(hair)
    hair = ndimage.binary_fill_holes(label == label[300, 1440 + 720])
    hair[:ref_rows[0] + 12] = True
    sdf = ndimage.distance_transform_edt(hair) - ndimage.distance_transform_edt(~hair)
    sdf = ndimage.gaussian_filter(sdf, 2.5)[:, 1440:2880]

    # Strand relief: local light/dark detail of the hair in each reference view.
    strands = {}
    for name in ('front', 'left', 'right', 'back', 'top'):
        im = Image.open(here / f'refs/{name}.png').convert('RGB')
        rgb = np.asarray(im, float); lum = rgb.mean(2)
        inside = ndimage.binary_erosion(ndimage.binary_closing(is_hair(rgb), iterations=2), iterations=3).astype(float)
        blur = lambda a, k: ndimage.gaussian_filter(a, k)
        local = blur(lum * inside, 24) / (blur(inside, 24) + 1e-3)
        strands[name] = np.tanh(blur((lum - local) * inside, 3.4) / 14).astype(np.float32)

    (here / 'data').mkdir(exist_ok=True)
    np.savez_compressed(here / 'data/measure.npz', support=H.astype(np.float32), profile=profile.astype(np.float32), unwrap=unwrap, hair=sdf.astype(np.float32),
                        **{f'edge_{k}': v.astype(np.float32) for k, v in edge.items()},
                        **{f'strand_{k}': v for k, v in strands.items()})
    (here / 'data/yaw.json').write_text(json.dumps({'scale': scale, 'top': [int(r[0]) for r in rows], 'bottom': [int(r[1]) for r in rows],
                                                    'ref_rows': [int(r) for r in ref_rows], 'yaw': [round(float(y), 2) for y in yaw]}))
    Image.fromarray(unwrap).save(here / 'data/unwrap.png')

if __name__ == '__main__':
    main()
