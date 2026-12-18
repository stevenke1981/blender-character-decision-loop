"""Build the independent mannequin first (--stage base), then dress a copy from body/base.blend.

SUBJECT=body blender -b --factory-startup --python-exit-code 1 -P build_body.py -- [--params FILE] [--save body/body.blend]
BaseBody includes torso, pelvis, legs and feet. Other parts stay separate: Shirt, Trousers, Shoe.L/R, Arm.L/R, optional Hand.L/R, Chest, Lace.L/R and the objects of head.blend.
Overlapping pieces of one garment are fused by a voxel remesh, while the separate forearms have closed triangle fans. Colour and the shallow
seams are functions of position, applied after the remesh.
"""
import hashlib
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hand_model
from build_head import fan, grid, linear, make, material, orient
from headform import blur, curve, gauss, smooth
from place import CODE, FLOOR, HERE, S

def world(q): q = np.asarray(q, float); return np.stack([q[..., 0] * S, -q[..., 2] * S, (FLOOR - q[..., 1]) * S], -1)      # (x, v, d) in reference pixels
def pixels(co): co = np.asarray(co, float); return np.stack([co[..., 0] / S, FLOOR - co[..., 2] / S, -co[..., 1] / S], -1)

def spine(points, step=8.):
    """Evenly spaced smooth curve through the points; extra columns (radii) are carried along."""
    q = np.asarray(points, float); t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q[:, :3], axis=0), axis=1))]; n = max(int(t[-1] / step), 2) + 1
    return np.stack([curve(np.linspace(0, t[-1], n), t, q[:, i]) for i in range(q.shape[1])], -1), np.linspace(0, t[-1], n)

def stack(rings):
    """Closed tube from rings (n, m, 3)."""
    n, m, _ = rings.shape; co = np.vstack([rings.reshape(-1, 3), rings[0].mean(0), rings[-1].mean(0)])
    return co, [grid(n, m), fan(0, m, n * m)[:, ::-1], fan((n - 1) * m, m, n * m + 1)]

def tube(points, sides=28, round_start=True, round_end=True):
    """Limb around a bone chain. Each point is (x, v, d, radius across, radius front to back)."""
    q, t = spine(points); axis = np.gradient(q[:, :3], axis=0); axis /= np.linalg.norm(axis, axis=1)[:, None]
    deep = np.array([0, 0, 1.]) - axis * axis[:, 2:]; deep /= np.linalg.norm(deep, axis=1)[:, None]; across = np.cross(axis, deep)
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False); ring = lambda c, i, k: c + k * (np.cos(a)[:, None] * across[i] * q[i, 3] + np.sin(a)[:, None] * deep[i] * q[i, 4])
    rings = [ring(q[i, :3], i, 1) for i in range(len(q))]; cap = np.radians([80, 60, 40, 20])
    if round_start: rings = [ring(q[0, :3] - axis[0] * q[0, 3] * np.sin(u), 0, np.cos(u)) for u in cap] + rings
    if round_end: rings += [ring(q[-1, :3] + axis[-1] * q[-1, 3] * np.sin(u), -1, np.cos(u)) for u in cap[::-1]]
    return stack(np.array(rings))

def slices(sec, name, side=1, top=None, grow=0., rows=None, bottom=None, limit=None):
    """Rings of a sliced part. top(az) and bottom(az) tilt the edges, as a neckline or a trouser hem does."""
    R, v, az = sec[name + '_R'], sec[name + '_rows'], np.radians(sec['az']); n = len(v) if rows is None else rows; s = np.linspace(0, 1, n)[:, None]
    lo = np.full(len(az), v[0]) if top is None else top(sec['az']); end = v[-1] if bottom is None else bottom(sec['az']); V = lo + (end - lo) * s; j = np.arange(len(az)); f = np.clip((V - v[0]) / (v[1] - v[0]), 0, len(v) - 1.001); i = f.astype(int); f -= i
    r = R[i, j] * (1 - f) + R[i + 1, j] * f + grow; r = r if limit is None else np.minimum(r, limit(sec['az'], V - lo)); cx, cd = np.interp(V, v, sec[name + '_x']), np.interp(V, v, sec[name + '_d'])
    return np.stack([side * (cx + r * np.sin(az)), V, cd + r * np.cos(az)], -1)

def fuse(name, pieces, cell, rounds, paint, mat):
    """Union of closed pieces as one smooth quad mesh. paint(q, normal) -> colour and outward offset per vertex, in pixels."""
    co, faces, base = [], [], 0
    for c, f in pieces: co.append(world(c)); faces += [k + base for k in f]; base += len(c)
    ob = make(name, np.vstack(co), faces, np.ones(3), mat); orient(ob); bpy.context.view_layer.objects.active = ob
    m = ob.modifiers.new('Fuse', 'REMESH'); m.mode = 'VOXEL'; m.voxel_size = cell * S; m.use_smooth_shade = True
    k = ob.modifiers.new('Relax', 'SMOOTH'); k.factor = .5; k.iterations = rounds
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get())); ob.modifiers.clear(); old = ob.data; ob.data = me; bpy.data.meshes.remove(old)
    n = len(me.vertices); co = np.empty(3 * n); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3); nor = np.empty(3 * n); me.vertices.foreach_get('normal', nor); nor = nor.reshape(-1, 3)
    col, off = paint(pixels(co), np.stack([nor[:, 0], -nor[:, 2], -nor[:, 1]], -1)); me.vertices.foreach_set('co', (co + nor * np.asarray(off)[:, None] * S).ravel())
    for a in list(me.color_attributes): me.color_attributes.remove(a)
    c = np.ones((n, 4), np.float32); c[:, :3] = col; me.color_attributes.new('Col', 'FLOAT_COLOR', 'POINT').data.foreach_set('color', c.ravel())
    if not me.materials: me.materials.append(mat)
    me.update(); return ob

def along(points, q):
    """Distance along a bone chain of the point closest to q, and the distance to it."""
    c, t = spine([r[:3] for r in points], 4.); d = np.linalg.norm(q[:, None] - c[None], axis=2) if len(q) < 4000 else np.vstack([np.linalg.norm(b[:, None] - c[None], axis=2) for b in np.array_split(q, len(q) // 4000 + 1)])
    i = d.argmin(1); return t[i], d[np.arange(len(q)), i], t[-1]

def stroke(a, b, a0, b0, a1, b1, w=2.):
    """1 along a straight seam from (a0, b0) to (a1, b1)."""
    u, v = a1 - a0, b1 - b0; t = np.clip(((a - a0) * u + (b - b0) * v) / (u * u + v * v), 0, 1); return gauss(np.hypot(a - a0 - t * u, b - b0 - t * v), abs(w))

def flip(points, side): q = np.array(points, float); q[:, 0] *= side; return q

def build_shirt(p, sec, mat):
    c = p['color']; base, dark = linear(c['shirt']), linear(c['shirt_shade']); s = p['shirt']; hem = sec['torso_rows'][-1]; ring, slope = s['collar_ring'], s['shoulder_slope']
    top = lambda az: curve(np.abs((az + 180) % 360 - 180), *np.array(s['neckline']).T)
    body = slices(sec, 'torso', top=top, rows=120, limit=lambda az, down: ring + down * np.interp(np.abs((az + 180) % 360 - 180), [0, 55, 90, 125, 180], slope)); mouth = body[0].copy(); mid = mouth.mean(0); inner = [mid + (mouth - mid) * k + [0, w, 0] for k, w in ((.80, 46), (.86, 30), (.93, 6), (.97, 0))]
    pieces = [stack(np.concatenate([np.array(inner), body, [body[-1] * [.97, 1, .97] + [0, 1, 0]]]))] + [tube(flip(s['sleeve'], k), 40, True, False) for k in (1, -1)]
    def paint(q, n):
        ax = np.abs(q[:, 0]); t, _, end = along(s['sleeve'], np.c_[ax, q[:, 1:]]); on = smooth(ax - curve(q[:, 1], *np.array(s['armhole']).T), -2, 2)
        az = np.degrees(np.arctan2(q[:, 0], q[:, 2] - mid[2])); collar = np.hypot(q[:, 1] - top(az), np.maximum(np.hypot(q[:, 0], q[:, 2] - mid[2]) - ring, 0)); line = lambda u, w=2.2: gauss(u, w)
        seam = np.maximum.reduce([line(collar - s['collar']) * (1 - on) * (q[:, 1] < 600), line(hem - q[:, 1] - s['hem']) * (1 - on), line(end - t - s['cuff']) * on, .45 * line(ax - curve(q[:, 1], *np.array(s['armhole']).T), 2.4) * (q[:, 1] < s['armhole'][-1][0])])
        fold = sum(g * gauss(ax - x0 - k * (q[:, 1] - v0), w) * gauss(q[:, 1] - v0, h) * np.where(n[:, 2] * f > 0, 1, 0) for x0, v0, k, w, h, g, f in s['folds'])
        mix = np.clip(.5 * seam, 0, 1)[:, None]; return base * (1 - mix) + dark * mix, -s['seam'] * seam + fold
    return fuse('Shirt', pieces, 4.5, 6, paint, mat)

def build_trousers(p, sec, mat):
    c = p['color']; base, dark = linear(c['trousers']), linear(c['trousers_shade']); s = p['trousers']; hem = lambda az: curve(np.abs((az + 180) % 360 - 180), *np.array(s['hem']).T)
    waist = sec['leg_R'][0].copy(); under = lambda az, down: waist - s['waist_tuck'][0] + 400 * smooth(down, *s['waist_tuck'][1:])            # stays inside the shirt
    pieces = [stack(np.concatenate([leg, [leg[-1] * [1, 1, 1] + [0, 1, 0]]])) for leg in (slices(sec, 'leg', k, bottom=hem, limit=under) for k in (1, -1))]
    def paint(q, n):
        ax = np.abs(q[:, 0]); cx, cd = (np.interp(q[:, 1], sec['leg_rows'], sec['leg_' + k]) for k in 'xd'); side = np.degrees(np.arctan2(ax - cx, q[:, 2] - cd))
        seam = np.maximum.reduce([gauss(hem(side) - q[:, 1] - s['cuff'], 2.2), .9 * gauss(side - 92, 1.6), .6 * gauss(ax, 2.2) * (q[:, 1] < s['crotch']), *(.8 * stroke(ax, q[:, 1], *l[:4]) * (n[:, 2] * l[4] > 0) for l in s['lines'])])
        fold = sum(g * gauss(q[:, 1] - v0 - k * (ax - x0), h) * gauss(ax - x0, w) * np.where(n[:, 2] * f > 0, 1, 0) for x0, v0, k, w, h, g, f in s['folds'])
        mix = np.clip(.6 * seam, 0, 1)[:, None]; return base * (1 - mix) + dark * mix, -s['seam'] * seam + fold
    return fuse('Trousers', pieces, 4.5, 5, paint, mat)

def build_shoes(p, sec, mat):
    c = p['color']; base, dark = linear(c['shoe']), linear(c['shoe_shade']); s = p['shoe']
    for side, tag in ((1, 'L'), (-1, 'R')):
        body = slices(sec, 'shoe', side, rows=60); centre = np.stack([side * np.interp(body[..., 1], sec['shoe_rows'], sec['shoe_x']), body[..., 1], np.interp(body[..., 1], sec['shoe_rows'], sec['shoe_d'])], -1)
        tuck = (1 - smooth(body[..., 1], *s['tuck'][1:])) * smooth(np.abs((sec['az'] + 180) % 360 - 180), 40, 75); out = body - centre; body = centre + out * (1 - s['tuck'][0] * tuck / np.linalg.norm(out, axis=-1))[..., None]      # heel and sides disappear into the trousers
        def paint(q, n):
            edge = FLOOR - q[:, 1] - s['sole']; sole = 1 - smooth(edge, -2, 2); groove = gauss(edge, 2.4); toe = gauss(q[:, 2] - s['toe'] - .0016 * (np.abs(q[:, 0]) - 160) ** 2, 2.2) * (1 - sole)
            px = np.abs(np.abs(q[:, 0]) - np.interp(q[:, 1], sec['shoe_rows'], sec['shoe_x'])); panel = gauss(px - s['panel'][0], 2.2) * smooth(q[:, 2], s['panel'][1] - 12, s['panel'][1]) * (1 - smooth(q[:, 2], s['toe'] - 6, s['toe'])) * (1 - sole)
            mix = np.clip(.75 * groove + .6 * toe + .6 * panel, 0, 1)[:, None]; return base * (1 - mix) + dark * mix, s['rim'] * sole - 3 * groove - 2 * toe - 2 * panel
        fuse('Shoe.' + tag, [stack(body)], 3., 3, paint, mat)
        def lace(v0, w, skew):                                            # a cord lying on the instep
            i = int(np.argmin(np.abs(sec['shoe_rows'] - v0))); R = sec['shoe_R'][i]; pts = []
            for u in np.linspace(-1, 1, 5):
                az = np.degrees(np.arctan2(u * w, R[0])) % 360; r = np.interp(az, np.r_[sec['az'], 360], np.r_[R, R[0]]); drop = skew * u
                r += np.interp(v0 + drop, sec['shoe_rows'], sec['shoe_R'][:, 0]) - R[0]; a = np.radians(az)
                pts.append((side * (sec['shoe_x'][i] + r * np.sin(a)), v0 + drop, sec['shoe_d'][i] + r * np.cos(a) + 2, 5.6, 5.6))
            return tube(pts, 10)
        laces = [lace(v0, w, k) for v0, w in s['laces'] for k in (5, -5)]
        if laces: fuse('Lace.' + tag, laces, 1.6, 1, lambda q, n: (np.broadcast_to(base, q.shape), np.zeros(len(q))), mat)

def arm_socket(stem, hand, scale):
    # Match the actual 32-point wrist rim. Keep the two capped meshes individually removable.
    rim = np.array([tuple(v.co) for v in hand.data.vertices[:32]])
    near = np.array([tuple(v.co) for v in hand.data.vertices[32:64]])
    proximal = pixels(rim - (near-rim)*.15)
    stem[-1, :3] = proximal.mean(0)
    stem[-1, 3:] = np.array([18., 29.]) * scale / S
    co, _ = tube(stem, 32, round_end=False)
    rings = world(co[:-2].reshape(-1, 32, 3))
    choices = [np.roll(row, i, axis=0) for row in (rim, rim[::-1]) for i in range(32)]
    order = min(range(len(choices)), key=lambda k: np.linalg.norm(rings[-1]-choices[k]))
    goal = choices[order]
    tangent = np.roll((near if order < 32 else near[::-1]), order % 32, axis=0)-goal
    for i in range(1, min(len(rings), 11)):
        t = (i-1)/10
        alpha = (1-t)**2*(1+2*t)
        rings[-i] += alpha*(goal - tangent*(.15 + (i-1)*.23) - rings[-i])
    # A short internal lip, with the visible ring coincident at rest and throughout wrist motion.
    lip = goal + .06*tangent + .04*(goal.mean(0)-goal)
    return stack(np.concatenate((rings, [goal, lip])))


def build_arms(p, mat):
    c = p['color']; skin, warm, nail = linear(c['skin']), linear(c['skin_shade']), linear(c['nail']); a = p['arm']; bones = [list(b) for b in a['bones']]
    for side, tag in ((1, 'L'), (-1, 'R')):
        if hand_model.enabled(p):
            hand, scale = hand_model.create(p, side, world, linear)
            coords, faces = arm_socket(flip(bones, side), hand, scale)
            arm = make('Arm.' + tag, coords, faces, skin, mat)
            # Separate the recessed lip's shading from the visible forearm.
            hand_model.sharp_ring(arm.data, len(coords) - 66)
            continue
        print('HANDS legacy: fingers follow the palm', flush=True)
        fingers = [flip(f, side) for f in a['fingers']]
        def paint(q, n):
            col = np.broadcast_to(skin, q.shape).copy(); off = np.zeros(len(q)); near = q[:, 1] > a['bones'][-1][1] - 30
            for f in fingers:
                t, r, end = along(f, q); tip = near & (r < f[-1][3] * 1.5) & (t > end - 5); col[tip] += (warm - skin) * .35
                if a['nails']:
                    up = np.array([side, -.25, 0]) if f is not fingers[-1] else np.array([0, -.2, 1.]); up = up / np.linalg.norm(up)
                    e = np.array(f[-1][:3]) - q; m = np.exp(-((e @ up + f[-1][3]) / 5) ** 2 - (e[:, 2 if up[2] == 0 else 0] / (.62 * f[-1][3])) ** 4 - ((e[:, 1] - 1) / 11) ** 4) * near
                    col += (nail - col) * (.7 * m)[:, None]
            return col, off
        fuse('Arm.' + tag, [tube(flip(bones, side), 36), tube(flip(a['palm'], side), 32)] + [tube(f, 18) for f in fingers], 2., 5, paint, mat)

def add_head(p):
    h = p['head']
    with bpy.data.libraries.load(str(CODE / 'head.blend')) as (src, dst): dst.objects = [n for n in src.objects]
    root = bpy.data.objects.new('Head', None); bpy.context.scene.collection.objects.link(root)
    for ob in dst.objects:
        if ob.type != 'MESH': bpy.data.objects.remove(ob); continue
        bpy.context.scene.collection.objects.link(ob); ob.parent = root
    root.scale = [h['scale']] * 3; root.location = world((0, h['floor'], h['d']))

def collect(name, objects):
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    for ob in objects:
        for old in list(ob.users_collection):
            old.objects.unlink(ob)
        col.objects.link(ob)
    return col


def base_key(p):
    data = {k: p[k] for k in ('base', 'head', 'chest', 'arm')}
    data['colors'] = [p['color'][k] for k in ('skin', 'skin_shade', 'nail')]
    data['scale'] = (S, FLOOR)
    if hand_model.enabled(p):
        data['hand_source'] = hand_model.SOURCE
        data['nail_tip'] = p['color'].get('nail_tip')
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode())
    digest.update((CODE / 'head.blend').read_bytes())
    return digest.hexdigest()


def foot_sections(points):
    # Keep each ring horizontal as the foot extends forward from the ankle.
    x, row, depth, width, length = np.asarray(points, float).T
    if not np.all(np.diff(row) > 0) or row[-1] >= FLOOR:
        raise ValueError('Foot rows must increase and leave room for the sole.')
    v = np.linspace(row[0], row[-1], 28)[:, None]
    a = np.linspace(0, 2 * np.pi, 36, endpoint=False)
    rings = np.stack(np.broadcast_arrays(np.interp(v, row, x) + np.interp(v, row, width) * np.sin(a),
                                         v, np.interp(v, row, depth) + np.interp(v, row, length) * np.cos(a)), -1)
    return stack(rings)


def build_base(p):
    b = p['base']
    skin = material('BodySkin', .5, sss=.25)
    pieces = [tube(b['torso'], 48, False, False)]
    for side in (1, -1):
        pieces.extend([tube(flip(b['leg'], side), 36), foot_sections(flip(b['foot'], side))])
    def flat(c):
        return lambda q, n: (np.broadcast_to(linear(c), q.shape), np.zeros(len(q)))
    body = fuse('BaseBody', pieces, 4, 4, flat(b['colour']), material('Mannequin', .6))
    if min(v.co.z for v in body.data.vertices) < 0:
        raise ValueError('Base body extends below the ground plane.')
    build_arms(p, skin)
    fuse('Chest', [tube(p['chest'], 48, False, True)], 5, 3, flat(p['color']['skin']), skin)
    info = {o.name: orient(o) for o in bpy.data.objects}
    add_head(p)
    col = collect('BASE', list(bpy.context.scene.objects))
    col['source'] = base_key(p)
    return info


def dress(p):
    base = HERE / 'base.blend'
    if not base.is_file():
        raise FileNotFoundError('Missing body/base.blend. Run build_body.py -- --stage base and inspect eight views first.')
    with bpy.data.libraries.load(str(base)) as (src, dst):
        if 'BASE' not in src.collections:
            raise ValueError('Expected a BASE collection in body/base.blend')
        dst.collections = ['BASE']
    col = dst.collections[0]
    if col.get('source') != base_key(p):
        raise ValueError('Base inputs changed. Rebuild and inspect body/base.blend before dressing.')
    bpy.context.scene.collection.children.link(col)
    sec = dict(np.load(HERE / 'data/sections.npz'))
    cloth = material('Cloth', .55, shine=.3)
    info = {}
    for name, fn, mat in [('OUTFIT', build_shirt, cloth), ('BOTTOM', build_trousers, cloth),
                          ('SHOES', build_shoes, material('Shoe', .6, shine=.3))]:
        before = set(bpy.context.scene.objects)
        fn(p, sec, mat)
        new = set(bpy.context.scene.objects) - before
        collect(name, sorted(new, key=lambda o: o.name))
        info.update({o.name: orient(o) for o in new})
    return info


def build(params, stage='dress'):
    if HERE != CODE / 'body':
        raise ValueError('Set SUBJECT=body before building the full body.')
    if stage not in ('base', 'dress'):
        raise ValueError('Expected --stage base or --stage dress')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    p = json.loads(Path(params).read_text(encoding='utf8'))
    return build_base(p) if stage == 'base' else dress(p)


if __name__ == '__main__':
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    opt = dict(zip(argv[::2], argv[1::2]))
    stage = opt.get('--stage', 'dress')
    print('MESH', json.dumps(build(opt.get('--params', HERE / 'params.json'), stage)))
    default = HERE / ('base.blend' if stage == 'base' else 'body.blend')
    target = Path(opt.get('--save', default)).resolve()
    if stage == 'dress' and target == (HERE / 'base.blend').resolve():
        raise ValueError('Choose a different output to preserve the base.')
    bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True)
