"""Head shape functions: measured slices plus the sculpt parameters in params.json. Needs only numpy."""
import json
import re

import numpy as np

S = 0.00037          # metres per reference pixel, crown to chin is about 24 cm
FLOOR = 919.0        # row that sits on Z = 0

def save_params(path, params):
    """Write params.json with each list on one line, so that it stays editable by hand."""
    text = json.dumps(params, indent=1)
    for _ in range(2): text = re.sub(r'\[\s*([^\[\]{}]*?)\s*\]', lambda m: '<' + re.sub(r'\s*\n\s*', ' ', m[1]) + '>', text)
    text = re.sub(r'\[\s*((?:<[^<>]*>,?\s*)+)\]', lambda m: '<' + re.sub(r'\s*\n\s*', ' ', m[1]).strip() + '>', text)
    text = text.replace('<', '[').replace('>', ']'); assert json.loads(text) == params
    with open(path, 'w', encoding='utf8', newline='\n') as f: f.write(text + '\n')

def gauss(x, s): return np.exp(-(x / s) ** 2)

def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)

def smax(a, b, k):
    h = np.clip(.5 + .5 * (a - b) / k, 0, 1)
    return b + (a - b) * h + k * h * (1 - h)

def blur(a, s, axis=0, wrap=False):
    n = int(3 * s) + 1
    w = np.exp(-(np.arange(-n, n + 1) / s) ** 2 / 2); w /= w.sum()
    p = [(0, 0)] * a.ndim; p[axis] = (n, n)
    b = np.pad(a, p, mode='wrap' if wrap else 'edge')
    return np.apply_along_axis(lambda m: np.convolve(m, w, 'valid'), axis, b)

def curve(x, xs, ys):
    """Keys resampled and blurred, so the surface has no shading kinks at them."""
    f = np.linspace(xs[0], xs[-1], 600)
    return np.interp(x, f, blur(np.interp(f, xs, ys), 150 / len(xs)))

def bilinear(img, row, col):
    row, col = np.clip(row, 0, img.shape[0] - 1.001), np.clip(col, 0, img.shape[1] - 1.001)
    r, c = row.astype(int), col.astype(int); fr, fc = row - r, col - c
    return (img[r, c] * (1 - fr) * (1 - fc) + img[r + 1, c] * fr * (1 - fc)
            + img[r, c + 1] * (1 - fr) * fc + img[r + 1, c + 1] * fr * fc)

def still_column(still, x, d):
    """Column where a point appears in a side still, given the still's (azimuth, axis column)."""
    a = np.radians(still[0]); return still[1] + x * np.cos(a) - d * np.sin(a)

def line(x, points):
    """Smooth curve through traced (x, row) points."""
    return curve(x, *np.array(points, float).T)

def inside(s, v, polygon):
    """Signed distance to a closed outline, positive inside."""
    p = np.array(polygon, float); q = np.roll(p, -1, 0); at = np.stack([s, v], -1)[..., None, :]; e = q - p; w = at - p
    t = np.clip((w * e).sum(-1) / (e * e).sum(-1), 0, 1); dist = np.sqrt(((w - e * t[..., None]) ** 2).sum(-1)).min(-1)
    y = at[..., 1]; crosses = (p[:, 1] > y) != (q[:, 1] > y); run = np.where(e[:, 1] == 0, 1e-9, e[:, 1])
    odd = (crosses & (at[..., 0] < p[:, 0] + (y - p[:, 1]) * e[:, 0] / run)).sum(-1) % 2
    return np.where(odd == 1, dist, -dist)

def to_world(x, v, d):
    x, v, d = np.broadcast_arrays(np.asarray(x, float), v, d)
    return np.stack([x * S, -d * S, (FLOOR - v) * S], -1)

class Head:
    def __init__(self, params, data, stills):
        self.p, self.data, self.stills, self._polar = params, data, stills, {}
        H = data['support'].astype(float)
        H = blur(blur(H, 5, 1), 4, 0, True)
        self.sym = (H + np.roll(H[::-1], 1, 0)) / 2
        # Ears widen the outline between these rows. Bridge over them.
        a, b, az = 428, 618, np.arange(360)
        side = (smooth(az, 38, 52) * (1 - smooth(az, 132, 146)) + smooth(az, 214, 228) * (1 - smooth(az, 308, 322)))[:, None]
        t = (np.arange(1024) - a) / (b - a)
        bridge = np.minimum(H, H[:, [a]] * (1 - t) + H[:, [b]] * t)
        self.hull = np.where((t > 0) & (t < 1), H * (1 - side) + bridge * side, H)
        q = data['profile'].astype(float)
        q[378:432] = np.interp(np.arange(378, 432), [377, 432], [q[376] - 1, q[433]])       # the brow is a separate part
        q = np.where((np.arange(1024) > 676) & (np.arange(1024) < 770), blur(q, 5), q)
        self.profile = blur(q, params['profile_blur'])                                   # pixel steps of the outline become ripples across the cheek

    def radius(self, name, az, v):
        """Polar radius of the convex slices given by the support function `name` ('sym' or 'hull')."""
        if name not in self._polar:
            h = getattr(self, name); k = np.arange(360)
            c = np.cos(np.radians(k[:, None] - k[None])); safe = np.maximum(c, .25)
            out = np.stack([np.where(c > .25, h[None, :, v] / safe, 1e9).min(1) for v in range(h.shape[1])], 1)
            out = blur(out, 2, 0, True); self._polar[name] = np.vstack([out, out[:1]]).T
        return bilinear(self._polar[name], v, az % 360)

    def key(self, name, v):
        return curve(v, self.p['skull']['v'], self.p['skull'][name])

    def skull(self, az, v):
        a = np.radians(az); n = self.key('n', v)
        depth = np.where(np.cos(a) >= 0, self.key('F', v), self.key('B', v))
        return ((np.abs(np.sin(a)) / self.key('W', v)) ** n + (np.abs(np.cos(a)) / depth) ** n) ** (-1 / n)

    def jaw_row(self, az):
        j = self.p['jaw']; return curve(np.abs((az + 180) % 360 - 180), j['az'], j['v'])

    def neck(self, az, v):
        a, b = (self.radius('sym', az, np.full(np.shape(v), q)) for q in (812., 846.))
        return a + (b - a) * (.5 + .9 * np.tanh((v - 829) / 45))

    def eye_opening(self, x, v):
        """Upper and lower row of the eyelid aperture at lateral x, and u from inner (0) to outer corner (1)."""
        e = self.p['eye']; a, b = e['upper'][0][0], e['upper'][-1][0]; u = np.clip((x - a) / (b - a), 0, 1)
        up, lo = line(x, e['upper']), line(x, e['lower']); mid = (up + lo) / 2
        shut = smooth(np.minimum(u, 1 - u), 0, .05)                          # both lids meet at the corners
        return mid + (up - mid) * shut, mid + (lo - mid) * shut, u

    def lid_fold(self, x):
        """Row of the eyelid crease at lateral x, and how strongly it shows there."""
        e = self.p['eye']['fold']; a, b = e[0][0], e[-1][0]
        return line(x, e), smooth(x, a - 2, a + 14) * (1 - smooth(x, b - 16, b + 4))

    def eyeball(self, x, v, grow=0):
        """Depth of the eyeball, enlarged by grow. Flat beyond its rim."""
        e = self.p['eye']; R = e['radius'] + grow
        q = np.hypot(x - e['x'], v - e['v']) / R
        q = np.where(q < .86, q, .86 + .1 * (1 - np.exp(-np.maximum(q - .86, 0) / .1)))      # level off smoothly, no kink
        return e['d'] + R * np.sqrt(1 - q * q)

    def mouth_row(self, x):
        m = self.p['mouth']; q = np.abs(x) / m['half']
        return m['v'] + m['bow'] * gauss(x, 13) - m['smile'] * smooth(q, .6, 1)

    def face(self, x, v, d0):
        """Sculpted depth at front-view position (x, v), given the plain skull depth d0 there."""
        p, ax = self.p, np.abs(x); e, n, m = p['eye'], p['nose'], p['mouth']
        d = d0 - e['socket'] * gauss(ax - e['socket_x'], 46) * gauss(v - e['v'] + 4, e['socket_height']) * (1 - gauss(ax, 22))
        d = d - m['corner_dip'] * gauss(ax - m['half'], 28) * gauss(v - m['v'], 24)
        d = d - m['smile_fold'] * self.smile_fold(ax, v, 5)
        # What the side outline adds in front of the skull belongs to the midline features: nose, lips, chin.
        relief = np.interp(v, np.arange(1024), self.profile) - self.key('F', v)
        w = p['midline']
        d = d + relief * smooth(v, 405, 430) * (1 - smooth(v, 742, 762)) * np.exp(-(ax / curve(v, w['v'], w['sigma'])) ** curve(v, w['v'], w['power']))
        x0, v0, rx, rv, rise = n['alar']
        q = np.hypot((ax - x0) / rx, (v - v0) / rv)
        d = d + rise * np.exp(-q ** n['alar_edge']) - n['alar_crease'] * gauss(q - 1.3, .16) * smooth(ax, x0 - 6, x0 + 8)      # wing, and the crease around it
        d = d - n['nostril'][4] * self.nostril(x, v)
        for (x0, v0, rx, rv), depth in ((m['philtrum'], m['philtrum_depth']), (m['chin_dip'], m['chin_dip_depth'])):
            d = d - depth * gauss(ax - x0, rx) * gauss(v - v0, rv)
        d = d - m['line'] * gauss(v - self.mouth_row(x), 2.6) * smooth(m['half'] + 4 - ax, 0, 12)
        # Eyelids follow the eyeball.
        up, lo, u = self.eye_opening(ax, v)
        mid = (e['upper'][0][0] + e['upper'][-1][0]) / 2
        a = (ax - mid) / 50; b = (v - e['v']) / 30; q = np.hypot(a, b) + 1e-6; out = np.maximum(q, 1)
        lid = self.eyeball(mid + (ax - mid) / out, e['v'] + (v - e['v']) / out, e['lid'])      # beyond the rim keep the rim's depth
        a, b = a / q, b / q; inward, outward, above, below = e['reach']         # how far the lid shape carries, per direction
        reach = np.where(a < 0, inward, outward) * a * a + np.where(b < 0, above, below) * b * b
        d = d + (lid - d) * np.exp(-(np.maximum(q - 1, 0) / reach) ** 2)
        row, fold = self.lid_fold(ax); span = smooth(u, .02, .22) * (1 - smooth(u, .72, .999))
        d = d + e['lid_roll'] * gauss(v - (row + up) / 2, 4) * fold + e['brow_roll'] * gauss(v - (row - 9), 7) * fold
        return d - e['crease'] * gauss(v - row, 2.4) * fold - e['bag'] * gauss(v - (lo + 15), 4) * span

    def smile_fold(self, ax, v, width):
        """1 along the soft line that runs from the nose wing past the mouth corner."""
        (x0, v0), (x1, v1) = self.p['mouth']['fold_line']; t = (v - v0) / (v1 - v0)
        return gauss(ax - (x0 + (x1 - x0) * t), width) * smooth(t, -.1, .3) * (1 - smooth(t, .5, 1.1))

    def nostril(self, x, v):
        """1 inside the nostril: a slanted ellipse whose inner end hangs lower."""
        x0, v0, rx, rv, _ = self.p['nose']['nostril']; dx = np.abs(x) - x0
        return np.exp(-((dx / rx) ** 2 + ((v - v0 + self.p['nose']['nostril_slant'] * dx) / rv) ** 2) ** 2)

    def surface(self, x, v):
        """Final skin depth at a front-view position, used to seat the brows."""
        n = self.key('n', v)
        return self.face(x, v, self.key('F', v) * np.maximum(1 - (np.abs(x) / self.key('W', v)) ** n, 0) ** (1 / n))
