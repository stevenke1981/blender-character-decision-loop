"""Build the head in Blender from measured slices (data/measure.npz) and params.json.

blender -b --factory-startup --python-exit-code 1 -P build_head.py -- [--params FILE] [--save head.blend]
Parts stay separate and editable: Skin, Hair, Eye.L/R, Brow.L/R, Ear.L/R.
"""
import json
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from headform import Head, bilinear, blur, curve, gauss, inside, line, smooth, still_column, to_world


def linear(hexa):
    c = np.array([int(hexa[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)

def grid(rows, cols, wrap=True):
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(cols if wrap else cols - 1), indexing='ij')
    k = (j + 1) % cols
    return np.stack([i * cols + j, (i + 1) * cols + j, (i + 1) * cols + k, i * cols + k], -1).reshape(-1, 4)

def fan(start, n, tip):
    j = np.arange(n); return np.stack([start + j, start + (j + 1) % n, np.full(n, tip)], -1)

def make(name, co, faces, color, material):
    used = np.unique(np.concatenate([f.ravel() for f in faces]))
    remap = np.zeros(len(co), int); remap[used] = np.arange(len(used))
    me = bpy.data.meshes.new(name)
    me.from_pydata(co[used].tolist(), [], [row for f in faces for row in remap[f].tolist()])
    col = np.ones((len(used), 4), np.float32); col[:, :3] = np.broadcast_to(color, (len(co), 3))[used]
    me.color_attributes.new('Col', 'FLOAT_COLOR', 'POINT').data.foreach_set('color', col.ravel())
    me.materials.append(material)
    me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool)); me.update()
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    return ob

def material(name, rough, coat=0., sss=0., shine=.5):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    a = m.node_tree.nodes.new('ShaderNodeVertexColor'); a.layer_name = 'Col'
    m.node_tree.links.new(a.outputs['Color'], b.inputs['Base Color'])
    for key, value in (('Roughness', rough), ('Coat Weight', coat), ('Subsurface Weight', sss), ('Subsurface Scale', .006), ('Specular IOR Level', shine)):
        b.inputs[key].default_value = value
    return m

def spaced(lo, hi, count, step, closed=False):
    """count positions in lo..hi with local spacing proportional to step(x)."""
    f = np.linspace(lo, hi, 4001); c = np.cumsum(1 / step(f)); c = (c - c[0]) / (c[-1] - c[0])
    return np.interp(np.arange(count) / (count if closed else count - 1), c, f)


def build_skin(h, mat):
    p = h.p; C = {k: linear(v) for k, v in p['color'].items()}; e = p['eye']
    az = spaced(-180, 180, 440, lambda a: .42 + 2.2 * smooth(np.abs(a), 42, 95), True)
    base = spaced(119, 784, 290, lambda v: 1.7 + 5 * (1 - smooth(v, 330, 400)) + 1.5 * smooth(v, 700, 780))
    AZ, VB = np.meshgrid(az, base); a = np.abs(AZ); aa = np.radians(az)
    J = h.jaw_row(az)[None]
    V = np.where(VB < 600, VB, 600 + (VB - 600) * (J - 600) / 184)      # last row runs along the jaw edge
    # Bend the rows so that one grid line runs along each eyelid margin. Beyond the corners they relax again.
    iu, il = (int(np.argmin(abs(base - q))) for q in (min(q[1] for q in e['upper']), max(q[1] for q in e['lower'])))
    xi, xo = e['upper'][0][0], e['upper'][-1][0]; knots = base[[0, iu, il, -1]].copy(); knots[[0, 3]] = e['v'] - 95, e['v'] + 95
    for _ in range(4):
        X = np.abs(h.skull(AZ, V) * np.sin(aa)); target = []
        for row, pick in ((iu, 0), (il, 1)):
            x = X[row]; edge = h.eye_opening(np.clip(x, xi, xo), None)[pick] + (pick - .5) * .8
            away = smooth(np.maximum(xi - x, x - xo), 0, 26); target.append(edge * (1 - away) + base[row] * away)
        for j in np.where(np.abs(az) < 70)[0]:
            bend = np.interp(base, knots, [knots[0], target[0][j], target[1][j], knots[3]])
            V[:, j] = np.where((base > knots[0]) & (base < knots[3]), bend, V[:, j])
    fade = 1 - smooth(a, 82, 104); side = smooth(a, 20, 80)             # fade: 1 where there is a jaw, 0 at the nape
    Rj = p['jaw']['round_front'] * (1 - side) + p['jaw']['round_side'] * side
    t = np.clip(1 - (J - V) / Rj, 0, 1)
    r = h.skull(AZ, V) - Rj * .85 * (1 - np.sqrt(1 - t * t)) * fade
    r = r + (h.neck(AZ, V) - r) * (1 - fade) * smooth(V, 520, 616)
    sd = bilinear(np.hstack([h.data['hair'], h.data['hair'][:, :1]]).astype(float), V, (AZ % 360) * 4)
    r = np.where((sd > 18) & (V < 420), np.minimum(r, np.maximum(h.radius('hull', AZ, V) - 36, 5)), r)     # stay under the hair
    X, D = r * np.sin(aa), r * np.cos(aa)
    hide = np.zeros(V.shape, bool); hide[iu + 1:il] = True; hide &= (np.abs(X) > xi) & (np.abs(X) < xo) & (a < 70)
    up = h.eye_opening(np.abs(X), V)[0]; top = line(np.abs(X), e['lash'])
    lash = smooth(V, top - .8, top + 1.2) * (V < up + 1.5) * smooth(np.abs(X), e['lash'][0][0], e['lash'][0][0] + 5) * (np.abs(X) < e['lash'][-1][0]) * (a < 70)
    D = D + (h.face(X, V, D) - D) * (1 - smooth(a, 62, 80))
    for i, j, push in ((iu + 1, iu, .3), (il - 1, il, -.3)): V[i] = np.where(hide[i], V[j] + push, V[i])
    D[hide] = np.minimum(D, h.eyeball(np.abs(X), V, -6))[hide]                          # first ring turns straight inward, the rest is dropped
    # Underside of the jaw, the neck, and the slanted cut.
    vj, f = V[-1], fade[-1]; vn = vj + p['jaw']['under'] * f + 2 + p['jaw']['ramp'] * smooth(np.abs(az), 64, 96); rn = h.neck(az, vn)
    k = (np.arange(1, 15) / 14)[:, None]
    under = (X[-1] + (rn * np.sin(aa) - X[-1]) * k, vj + (vn - vj) * k ** 2 - 5 * np.sin(np.pi * k) * f, D[-1] + (rn * np.cos(aa) - D[-1]) * k)
    cut = curve(np.abs(az), p['neck_cut']['az'], p['neck_cut']['v'])
    Vn = vn + (cut - vn) * (np.arange(1, 35) / 34)[:, None]
    edge = p['neck_cut']['round']; tail = np.clip(1 - (cut - Vn) / edge, 0, 1)
    R = h.neck(np.broadcast_to(az, Vn.shape), Vn) - .8 * edge * (1 - np.sqrt(1 - tail ** 2))
    neck = (R * np.sin(aa), Vn, R * np.cos(aa))
    c = np.array([.7, .4, .1])[:, None]
    cap = tuple(q[-1] * c + q[-1].mean() * (1 - c) for q in neck)
    X3, V3, D3 = (np.vstack(q) for q in zip((X, V, D), under, neck, cap))
    # Relax only the junction of chin and neck.
    n0 = len(base); w = np.zeros(len(X3)); w[n0 - 3:n0 + 24] = 1; w = blur(w, 2)[:, None]
    for _ in range(14):
        for A in (X3, V3, D3):
            B = A.copy(); B[1:-1] = (A[:-2] + A[2:] + np.roll(A, 1, 1)[1:-1] + np.roll(A, -1, 1)[1:-1]) / 4
            A += (B - A) * w * .6
    rows, n = X3.shape; size = rows * n
    co = np.vstack([to_world(X3, V3, D3).reshape(-1, 3), to_world(0, 117, 0)[None], to_world(0, cut.mean(), neck[2][-1].mean())[None]])
    H = np.zeros(X3.shape, bool); H[:n0] = hide; F = grid(rows, n); F = F[H.ravel()[F].sum(1) < 4]

    col = np.tile(C['skin'], (rows, n, 1)); ax = np.abs(X3); front = np.abs(np.broadcast_to(az, X3.shape)) < 75
    def tint(weight, c):
        weight = (np.clip(weight, 0, 1) * front)[..., None]; col[:] = col * (1 - weight) + c * weight
    m = p['mouth']; q = ax < m['half']; mr = h.mouth_row(X3); paint = p['paint']
    tint(.45 * gauss(ax - 120, 45) * gauss(V3 - 545, 45) + .4 * gauss(ax, 38) * gauss(V3 - 568, 30), C['blush'])
    tint(.45 * gauss(ax - 60, 26) * gauss(V3 - 428, 22), C['blush'])
    for x0, v0, rx, rv, strength in paint['shade']: tint(strength * gauss(ax - x0, rx) * gauss(V3 - v0, rv), C['shade'])      # warm occlusion
    for x0, v0, rx, rv, strength in paint['light']: tint(strength * gauss(ax - x0, rx) * gauss(V3 - v0, rv), C['light'])
    tint(paint['smile'] * h.smile_fold(ax, V3, 7), C['shade']); row, fold = h.lid_fold(ax); tint(paint['fold'] * gauss(V3 - row, 2.2) * fold, C['shade'])
    x0, v0, rx, rv, _ = p['nose']['alar']; rim = np.hypot((ax - x0) / rx, (V3 - v0) / rv)
    tint(paint['wing'] * gauss(rim - 1.28, .14) * smooth(ax, x0 - 4, x0 + 10), C['shade'])
    top = mr - line(ax, m['upper']); low = mr + line(ax, m['lower'])
    under, below, reach, rv = paint['under_lip']; tint(under * gauss(ax, reach) * gauss(V3 - low - below, rv) * (V3 > low - 2), C['shade'])      # shadow that hugs the lower lip
    tint(smooth(V3, top - 1.5, top + 1.5) * (V3 <= mr) * q * .95, C['upper_lip'])
    tint((1 - smooth(V3, low - 4, low + 1.5)) * (V3 > mr) * q * .85, C['lower_lip'])
    tint(paint['lip_edge'] * smooth(ax, 24, 56) * (1 - smooth(V3, low - 4, low + 1.5)) * (V3 > mr) * q, C['lip_side'])
    tint(paint['lip_depth'] * np.exp(-np.maximum(mr - V3, 0) / 4) * (V3 <= mr) * (V3 > top) * q, C['lip_line'])          # the upper lip darkens towards the line
    tint(.95 * gauss(V3 - mr, 1.5) * (1 - smooth(ax, m['half'] - 6, m['half'] + 4)), C['lip_line'])
    tint(.9 * h.nostril(X3, V3), C['lip_line'] * .6)
    side = np.abs(np.broadcast_to(az, X3.shape)); ns = p['neck_shadow']                        # painted: the neck's own tone, and the shadow the jaw throws on it
    tone = smooth(np.arange(rows - n0), 2, 16)[:, None] * (1 - smooth(side[n0:], 100, 165)); end = curve(side[n0:], ns['az'], ns['v'])
    cast = (1 - smooth(V3[n0:], end - ns['soft'], end + ns['soft'])) * smooth(np.arange(rows - n0), 0, 5)[:, None] * (1 - smooth(side[n0:], 98, 116))
    col[n0:] *= (1 - np.array(p['neck_shade']) * tone[..., None]) * (1 - np.array(ns['depth']) * cast[..., None])
    col[-3:] = C['cut']
    L = np.zeros(X3.shape); L[:n0] = np.where(hide, (np.arange(n0)[:, None] < (iu + il) / 2) * smooth(np.abs(X), xi + 8, xi + 22), lash); tint(L, C['lash'])
    return make('Skin', co, [F, fan(0, n, size), fan(size - n, n, size + 1)[:, ::-1]],
                np.vstack([col.reshape(-1, 3), C['skin'], C['cut']]), mat)


def strand_relief(h, X, V, D, N):
    """Blend the strand detail visible in each reference view onto the hair by facing direction."""
    e = np.radians(68)       # the "top" reference is really a 68 degree high angle
    L, R = h.stills['left'], h.stills['right']; face = lambda still: (np.sin(np.radians(still[0])), 0, np.cos(np.radians(still[0])))
    views = {'front': ((0, 0, 1), V, 512 + X), 'back': ((0, 0, -1), V, 512 - X),
             'left': (face(L), V, still_column(L, X, D)), 'right': (face(R), V, still_column(R, X, D)),
             'top': ((0, np.sin(e), np.cos(e)), 300 + 1.11 * (D * np.sin(e) + V * np.cos(e)), 512 + 1.017 * X)}
    num = den = 0
    for name, (direction, row, col) in views.items():
        w = np.maximum(N @ np.array(direction, float), 0) ** 12 * (.3 if name == 'top' else 1)
        gain = h.p['hair']['crown_strand' if name == 'top' else 'strand']
        num = num + w * gain * bilinear(h.data['strand_' + name].astype(float), row, col); den = den + w
    return num / (den + 1e-6)

# Parting on his left, traced in the side view as (s, v).
PART = [(452, 246), (480, 216), (520, 200), (560, 191), (600, 187), (650, 189), (700, 197)]

# Sweeping locks on his right, lower edges traced in the right still as (s, v): the hair below each edge sits deeper.
LOCKS = [[(428, 225), (440, 245), (470, 265), (510, 280), (535, 283), (580, 275), (620, 258), (640, 254)],
         [(422, 175), (440, 187), (480, 196), (530, 196), (580, 185), (640, 165)]]
# Scalloped hem at the nape, traced in the back still as (column - 512, v).
HEM = [(-140, 627), (-128, 643), (-104, 656), (-92, 662), (-80, 659), (-56, 669), (-44, 669), (-32, 662), (-20, 671), (4, 677), (28, 670),
       (40, 662), (52, 670), (64, 668), (76, 661), (88, 663), (100, 660), (112, 651), (124, 648), (136, 634)]

def build_hair(h, mat):
    p = h.p['hair']; n = 540; az = np.arange(n) * 360 / n; aa = np.radians(az)
    v = np.r_[106 + 34 * (np.arange(34) / 34) ** 2, np.arange(140, 702, 2.2)]
    AZ, V = np.meshgrid(az, v); sdf = np.hstack([h.data['hair'], h.data['hair'][:, :1]]).astype(float)
    gv, ga = np.gradient(sdf)                                             # slide the nearest vertices onto the hairline, for a clean edge
    for _ in range(2):
        sd, dv, da = (bilinear(q, V, AZ % 360 * 4) for q in (sdf, gv, ga)); move = np.where((np.abs(sd) < 1.5) & (V > 150) & (V < 600), sd / (dv * dv + da * da + .05), 0)
        V, AZ = V - np.clip(move * dv, -1, 1), AZ - np.clip(move * da, -1.2, 1.2) / 4
    aa = np.radians(AZ); a = np.abs((AZ + 180) % 360 - 180)
    skull = h.skull(AZ, V); skull = skull + (h.neck(AZ, V) - skull) * smooth(a, 82, 104) * smooth(V, 520, 616)      # same nape as the skin
    cap = 200 - (200 - p['sideburn']) * smooth(V, 400, 470) * (1 - smooth(a, 98, 118))
    hull = h.radius('hull', AZ, np.maximum(V, 116)) * np.sqrt(np.clip((V - 105.4) / 10.6, 0, 1))      # round off the crown
    r = np.where(V < 200, hull, skull + np.clip(hull - skull, 3, cap))
    s = still_column(h.stills['left'], np.abs(r * np.sin(aa)), r * np.cos(aa)); near = 1 - smooth(((s - 628) / 62) ** 2 + ((V - 530) / 76) ** 2, .75, 1.35)    # tuck in under the ears
    r = r + (np.minimum(r, skull + 12) - r) * near * (a > 50) * (a < 140)
    sd = bilinear(sdf, V, AZ % 360 * 4)
    w = smooth(a, 128, 146) * smooth(V, 560, 610); hem = np.interp(-r * np.sin(aa), *np.array(HEM, float).T)
    sd = sd * (1 - w) + (hem - V) * .8 * w
    lift = np.sqrt(1 - (1 - np.clip(sd / p['edge'], 0, 1)) ** 2)[..., None]
    P = np.stack([r * np.sin(aa), -V, r * np.cos(aa)], -1)              # x, up, depth
    N = np.cross(np.roll(P, -1, 1) - np.roll(P, 1, 1), np.gradient(P, axis=0))
    N /= np.linalg.norm(N, axis=-1, keepdims=True) + 1e-9
    N *= np.where((N * P * [1, 0, 1]).sum(-1, keepdims=True) < 0, -1, 1)
    amp = strand_relief(h, P[..., 0], V, P[..., 2], N)
    amp *= 1 - .75 * smooth(P[..., 2], 205, 250)                         # keep the tip of the quiff smooth
    s = still_column(h.stills['left'], P[..., 0], P[..., 2])
    amp -= p['part'] * gauss(V - np.interp(s, *np.array(PART).T), 6) * smooth(s, 445, 462) * (1 - smooth(s, 640, 720)) * (P[..., 0] > 60)
    s = still_column(h.stills['right'], P[..., 0], P[..., 2])
    for edge, depth in zip(LOCKS, p['lock']):
        below = V - np.interp(s, *np.array(edge, float).T)
        on = smooth(s, edge[0][0] - 4, edge[0][0] + 40) * (1 - smooth(s, 600, 660)) * smooth(-P[..., 0], 50, 95)
        step = smooth(below, -5, 4) * np.exp(-np.maximum(below, 0) / 42) * on
        amp = amp * (1 - p['lock_calm'] * step) - depth * step
    amp = np.maximum(amp, skull + 2 - r)                                 # grooves never cut through to the scalp
    P += N * (amp * smooth(V, 106, 122) * smooth(sd, 0, 10))[..., None]
    shade = np.clip(1 + p['groove_paint'] * np.clip(amp, -14, 5), .3, 1.3)
    inner = np.minimum(skull - 5, r); root = np.stack([inner * np.sin(aa), -V, inner * np.cos(aa)], -1)
    P = root + (P - root) * lift
    co = np.vstack([to_world(P[..., 0], -P[..., 1], P[..., 2]).reshape(-1, 3), to_world(0, 105.8, 0)[None]])
    F = grid(len(v), n)
    return make('Hair', co, [F[(sd.ravel()[F] > -3).any(1)], fan(0, n, sd.size)],
                np.vstack([(shade[..., None] * linear(h.p['color']['hair'])).reshape(-1, 3), linear(h.p['color']['hair'])]), mat)


def build_eyes(h, mat):
    e = h.p['eye']; C = {k: linear(v) for k, v in h.p['color'].items()}; R = e['radius']; n = 48
    ip, ii = np.arcsin(e['pupil'] / R), np.arcsin(e['iris'] / R)
    th = np.r_[np.linspace(.02, ip, 5), np.linspace(ip + .01, ii - .05, 7), ii - .04, ii, ii + .01, np.linspace(ii + .06, np.pi - .05, 26)]
    T, P = np.meshgrid(th, np.arange(n) * 2 * np.pi / n, indexing='ij'); K = T[..., None]
    col = np.where(K <= ip, .004, np.where(K < ii - .045, C['iris'], np.where(K <= ii, C['iris'] * .18, C['sclera'])))
    lit = (K > ip) & (K < ii - .045); col = np.where(lit, col * (1 + e['iris_glow'] * np.sin(P)[..., None]), col)      # lighter towards the bottom
    for side, tag in ((1, 'L'), (-1, 'R')):
        x, z = R * np.sin(T) * np.cos(P), R * np.cos(T); t = side * np.radians(e['yaw'])      # iris looks slightly outward
        co = to_world(side * e['x'] + x * np.cos(t) + z * np.sin(t), e['v'] + R * np.sin(T) * np.sin(P), e['d'] + z * np.cos(t) - x * np.sin(t)).reshape(-1, 3)
        tip = to_world(side * e['x'] + R * np.sin(t), e['v'], e['d'] + R * np.cos(t))[None]
        make('Eye.' + tag, np.vstack([co, tip]), [grid(len(th), n), fan(0, n, T.size)], np.vstack([col.reshape(-1, 3), [[.004] * 3]]), mat)
        # painted catchlight, as on the reference
        gx, gv = side * e['x'] + R * np.sin(t) + e['glint'][0], e['v'] + e['glint'][1]; g = np.arange(16) * np.pi / 8
        disc = [(gx + q * np.cos(g), gv + q * np.sin(g)) for q in (e['glint'][2], e['glint'][2] / 2)]
        make('Glint.' + tag, np.vstack([to_world(a, b, h.eyeball(np.abs(a), b, 1.2)) for a, b in disc] + [to_world(gx, gv, h.eyeball(np.abs(np.array(gx)), gv, 1.2))[None]]),
             [grid(2, 16)[:, ::-1], fan(16, 16, 32)], [e['glint'][3]] * 3, mat)

def build_brows(h, mat):
    b = h.p['brow']; t = np.linspace(0, 1, 40)
    def ev(q):
        q = np.array(q, float); f = np.linspace(0, 1, 400)
        return np.stack([blur(np.interp(f, np.linspace(0, 1, len(q)), q[:, i]), 16)[(t * 399).astype(int)] for i in (0, 1)], -1)
    A, B = ev(b['top']), ev(b['bottom']); w = np.linspace(0, 1, 13)
    pinch = np.sqrt(1 - np.maximum(1 - t / .07, 0) ** 2)[:, None, None]  # round the inner end
    tail = np.sqrt(1 - np.maximum((t - .93) / .07, 0) ** 2)[:, None, None]
    wt = .5 + (w[None, :, None] - .5) * (.35 + .65 * pinch) * tail; G = A[:, None] * (1 - wt) + B[:, None] * wt
    end = np.sqrt(np.clip(1 - np.maximum(np.maximum(.09 - t, 0) / .09, np.maximum(t - .7, 0) / .32) ** 2, 0, 1))[:, None]
    dome = np.sqrt(np.maximum(1 - np.abs(2 * w - 1) ** 3.2, 0)) * end
    x, v = G[..., 0], G[..., 1]
    d = h.surface(x, v) - 5 + (b['thick'] + 5) * dome
    x = x + dome * b['thick'] * .7 * smooth(x, 90, 170)                 # push sideways where the temple turns away
    for side, tag in ((1, 'L'), (-1, 'R')):
        make('Brow.' + tag, to_world(side * x, v, d).reshape(-1, 3), [grid(40, 13, False)], linear(h.p['color']['brow']), mat)

EAR = np.array([(580, 474), (587, 456), (604, 441), (640, 435), (670, 447), (685, 474), (687, 504), (679, 534), (661, 561),
                (640, 588), (619, 600), (598, 604), (580, 597), (572, 576), (566, 545), (568, 510), (580, 474)], float)

# Inside the ear, traced in the same view: the hollow framed by the rolled rim, and the deeper bowl within it.
EAR_HOLLOW = [(606, 486), (610, 475), (620, 464), (632, 459), (645, 458), (655, 461), (662, 468), (667, 480), (668, 500), (665, 520), (656, 540), (640, 553),
              (618, 558), (600, 559), (592, 558), (593, 552), (600, 541), (603, 528), (600, 516), (605, 502)]
EAR_BOWL = [(606, 501), (613, 494), (622, 498), (630, 506), (635, 517), (636, 530), (632, 543), (622, 551), (606, 556), (593, 557), (594, 552), (601, 541), (604, 528), (601, 516)]

def build_ears(h, mat):
    """Outline traced in the side view (s, v). Front sheet carries the relief, back sheet closes it."""
    e = h.p['ear']; n = 192; C = {k: linear(v) for k, v in h.p['color'].items()}
    seg = np.r_[0, np.cumsum(np.hypot(*np.diff(EAR, axis=0).T))]
    ring = blur(np.stack([np.interp(np.arange(n) / n * seg[-1], seg, EAR[:, i]) for i in (0, 1)], -1), 4.4, 0, True)
    c = np.array([617, 525.])
    spread = lambda U: (c[0] + (ring[:, 0] - c[0]) * U, c[1] + (ring[:, 1] - c[1]) * U)
    plane = lambda s, v: e['base_x'] + e['flare'] * np.clip((s - e['open'][0]) / (e['open'][1] - e['open'][0]), -.1, 1.1) * curve(v, e['v'], e['spread']) - (22 + e['tuck'] * (1 - smooth(v, 470, 500))) * (1 - smooth(s, 564, 598))     # front edge sinks into the cheek
    U = np.linspace(0, 1, 64)[1:, None]; s, v = spread(U)
    hollow, bowl = inside(s, v, EAR_HOLLOW), inside(s, v, EAR_BOWL)
    sharp = 1 - smooth(v + .5 * (s - 606), 500, 545)                      # the rim is undercut above and melts into the lobe below
    scapha = smooth(hollow, -2, 5) * sharp + smooth(hollow, 0, 22) * (1 - sharp); bowl_edge = 1 - smooth(v, 515, 548)
    out = (plane(s, v) + e['rim'] * gauss(hollow + 9, 8) * smooth(s, 600, 645) * (.3 + .7 * sharp)
           - e['hollow'] * scapha - e['bowl'] * (smooth(bowl, -1, 8) * bowl_edge + smooth(bowl, 0, 16) * (1 - bowl_edge))
           + 4 * np.exp(-((s - 594) / 9) ** 2 - ((v - 526) / 13) ** 2) - 6 * np.maximum((U - .9) / .1, 0) ** 2)
    notch = np.exp(-((s - 595) / 6) ** 2 - ((v - 552) / 7) ** 2)
    deep = np.clip(.62 * gauss(hollow - 3, 6) * sharp * (1 - smooth(v, 492, 506)) + (.6 * gauss(bowl - 3, 6) * bowl_edge + .25 * smooth(bowl, 0, 12)) * smooth(s, 604, 616) + .85 * notch + .15 * smooth(bowl, 0, 6), 0, .9)[..., None]
    blush = (.35 * smooth(hollow, 0, 10))[..., None]
    col = (C['skin'] * (1 - blush) + C['ear_inner'] * blush); col = (col * (1 - deep) + C['ear_deep'] * deep).reshape(-1, 3)
    Ub = np.array([.97, .88, .7, .45, .2])[:, None]; sb, vb = spread(Ub)
    ob = plane(sb, vb) - np.array([9, 13, 24, 48, 62])[:, None] * e['thick'] / 13
    X = np.r_[out.ravel(), ob.ravel(), out[0].mean(), ob[-1].mean()]
    Y = np.r_[v.ravel(), vb.ravel(), v[0].mean(), vb[-1].mean()]
    azimuth, axis = h.stills['left']; t = np.radians(azimuth)                   # back from the still's column to depth
    Z = (axis + X * np.cos(t) - np.r_[s.ravel(), sb.ravel(), s[0].mean(), sb[-1].mean()]) / np.sin(t)
    rows = len(out) + len(ob); size = rows * n
    faces = [grid(rows, n), fan(0, n, size), fan(size - n, n, size + 1)[:, ::-1]]
    col = np.vstack([col, np.tile(C['skin'], (sb.size, 1)), [C['blush']], [C['skin']]])
    for side, tag in ((1, 'L'), (-1, 'R')):
        make('Ear.' + tag, to_world(side * X, Y, Z), faces, col, mat)


def orient(ob):
    """Consistent outward normals. The outermost face of a part must point away from the part's centre."""
    bm = bmesh.new(); bm.from_mesh(ob.data); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    centre = np.mean([v.co for v in bm.verts], 0)
    if ob.name.startswith('Brow'): centre = np.array([0, 0, centre[2]])
    far = max(bm.faces, key=lambda f: np.linalg.norm(np.array(f.calc_center_median()) - centre))
    if np.dot(far.normal, np.array(far.calc_center_median()) - centre) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    quads = sum(len(f.verts) == 4 for f in bm.faces)
    info = {'verts': len(bm.verts), 'faces': len(bm.faces), 'quad_pct': round(100 * quads / len(bm.faces), 1),
            'overshared_edges': sum(len(e.link_faces) > 2 for e in bm.edges), 'open_edges': sum(len(e.link_faces) == 1 for e in bm.edges)}
    bm.free()
    return info

def build(params):
    for block in (bpy.data.objects, bpy.data.meshes, bpy.data.materials):
        for item in list(block): block.remove(item)
    h = Head(json.loads(Path(params).read_text(encoding='utf8')), dict(np.load(HERE / 'data/measure.npz')),
             json.loads((HERE / 'data/stills.json').read_text()))
    skin = material('Skin', .5, sss=.25)
    build_skin(h, skin); build_ears(h, skin)
    build_hair(h, material('Hair', .46, shine=.3)); build_brows(h, material('Brow', .5)); build_eyes(h, material('Eye', .35, shine=.2))
    return {o.name: orient(o) for o in bpy.data.objects}

if __name__ == '__main__':
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    opt = dict(zip(argv[::2], argv[1::2]))
    print('MESH', json.dumps(build(opt.get('--params', HERE / 'params.json'))))
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(opt.get('--save', HERE / 'head.blend')).resolve()), compress=True)
