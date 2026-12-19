"""Blender background script. Build or reuse an FK rig from a finished static A-pose and key a contact test."""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hand_model
import motion_rig
import hem_motion

parser = argparse.ArgumentParser()
parser.add_argument('--out', required=True)
parser.add_argument('--joints', help='Optional JSON of absolute Blender landmarks in metres, facing -Y')
parser.add_argument('--map', type=Path, help='JSON mapping standard body bone names to actual names')
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
out = Path(args.out).resolve()
if not bpy.app.background or not bpy.data.filepath or out.exists():
    raise RuntimeError('Use a saved static file in background mode and a new output directory.')
sc = bpy.context.scene
view = bpy.context.view_layer
meshes = [o for o in sc.objects if o.type == 'MESH' and not o.get('stage')]
hands = hand_model.pair(meshes)
existing = any(o.type=='ARMATURE' and not o.get('stage') for o in sc.objects)
if not meshes:
    raise ValueError('No character meshes')
previous = None
if existing:
    if args.joints:
        raise ValueError('Existing rigs use their rest joints. Omit --joints.')
    mapping = json.loads(args.map.read_text(encoding='utf-8-sig')) if args.map else json.loads(motion_rig.unique_rig(sc).get('motion_roles','{}'))
    rig, hand_frames, cfg, previous = motion_rig.reuse(sc, meshes, hands, mapping)
    data = rig.data
else:
    if args.map or any(o.animation_data for o in sc.objects):
        raise ValueError('Expected a static unbound model or a compatible FK rig.')
    if any(o.vertex_groups or o.data.users > 1 or o.data.shape_keys for o in meshes):
        raise ValueError('Use independent meshes without existing weights or shape keys. Preserve the source file.')


def template():
    root = Path(bpy.data.filepath).parent
    p, v = [json.loads((root / f).read_text(encoding='utf-8-sig')) for f in ('params.json', 'view.json')]
    def world(r):
        return [r[0] * v['metres_per_px'], -r[2] * v['metres_per_px'], (v['floor'] - r[1]) * v['metres_per_px']]
    leg, arm = p['base']['leg'], p['arm']['bones']
    return dict(hip=world(leg[0]), knee=world(leg[3]), ankle=world(leg[-1]),
                toe=world(p['base']['foot'][-1]), shoulder=world(arm[0]), elbow=world(arm[2]),
                wrist=world(arm[-1]), hand=world(p['arm']['palm'][-1]),
                neck=world(p['chest'][0]), crown=world([0, v['top'], 0]))


if not existing:
    cfg = json.loads(Path(args.joints).read_text(encoding='utf-8-sig')) if args.joints else template()
j = {k: Vector(v) for k, v in cfg.items()}
if not (j['crown'].z > j['neck'].z > j['shoulder'].z > j['hip'].z > j['knee'].z > j['ankle'].z > 0):
    raise ValueError('Check landmark heights and the origin at ground level.')
if not (0 < j['shoulder'].x < j['elbow'].x < j['wrist'].x and j['hip'].x > 0):
    raise ValueError('Expected a symmetric A pose with positive X on the character left.')
H = j['crown'].z
hip = Vector((0, j['hip'].y, j['hip'].z))
waist = hip.lerp(j['neck'], .42)
chest = hip.lerp(j['neck'], .81)
jaw = j['neck'].lerp(j['crown'], .14)
if not existing:
    data = bpy.data.armatures.new('Biped')
    rig = bpy.data.objects.new('Motion rig', data)
    sc.collection.objects.link(rig)
    view.objects.active = rig
    rig.select_set(True)
    rig.show_in_front = True
    data.display_type = 'OCTAHEDRAL'
    bpy.ops.object.mode_set(mode='EDIT')

    def bone(name, a, b, parent=None):
        ob = data.edit_bones.new(name)
        ob.head, ob.tail = a, b
        if parent:
            ob.parent = data.edit_bones[parent]
        ob.use_deform = name != 'root'

    bone('root', (0, 0, 0), (0, -H * .09, 0))
    bone('pelvis', hip, waist, 'root')
    bone('spine', waist, chest, 'pelvis')
    bone('chest', chest, j['neck'], 'spine')
    bone('neck', j['neck'], jaw, 'chest')
    bone('head', jaw, j['crown'], 'neck')
    for tag, side in [('.L', 1), ('.R', -1)]:
        q = {k: Vector((v.x * side, v.y, v.z)) for k, v in j.items()}
        bone('clavicle' + tag, chest, q['shoulder'], 'chest')
        bone('upper_arm' + tag, q['shoulder'], q['elbow'], 'clavicle' + tag)
        bone('forearm' + tag, q['elbow'], q['wrist'], 'upper_arm' + tag)
        bone('hand' + tag, q['wrist'], q['hand'], 'forearm' + tag)
        bone('thigh' + tag, q['hip'], q['knee'], 'pelvis')
        bone('shin' + tag, q['knee'], q['ankle'], 'thigh' + tag)
        bone('foot' + tag, q['ankle'], q['toe'], 'shin' + tag)
    hand_frames = {}
    for hand in hands:
        tag, basis, _ = hand_model.attach_bones(hand, data)
        hand_frames[tag] = basis
    bpy.ops.object.mode_set(mode='OBJECT')
    view.update()


def bind(o):
    if o in hands:
        return hand_model.bind(o, rig)
    n = len(o.data.vertices)
    if not n:
        raise ValueError('Empty mesh ' + o.name)
    co = np.empty(n * 3, np.float32)
    o.data.vertices.foreach_get('co', co)
    m = np.array(o.matrix_world)
    x, y, z = (co.reshape(n, 3) @ m[:3, :3].T + m[:3, 3]).T
    w = {}
    def ramp(t, center, width):
        a = np.clip(.5 + (t - center) / (2 * width), 0, 1)
        return a * a * (3 - 2 * a)
    def add(key, amount):
        w[key] = w.get(key, 0) + amount
    def torso(a):
        u = ramp(z, waist.z, .065 * H)
        v = ramp(z, chest.z, .047 * H)
        add('pelvis', a * (1 - u))
        add('spine', a * u * (1 - v))
        add('chest', a * u * v)
    name = o.name
    if 'rig_bone' in o:
        add(o['rig_bone'], np.ones(n))
    elif o.parent and o.parent.name == 'Head':
        add('head', np.ones(n))
    elif name == 'Chest':
        a = ramp(z, j['neck'].z, .043 * H)
        add('neck', a)
        add('chest', 1 - a)
    elif name in ('Shirt', 'Arm.L', 'Arm.R'):
        if name == 'Shirt':
            # A short sleeve only. The side of a flared hem is never part of the arm.
            span = j['shoulder'].z - j['elbow'].z
            sleeve = ramp(np.abs(x), j['shoulder'].x, H * .03)
            sleeve *= ramp(z, j['elbow'].z + .22 * span, .20 * span)
        else:
            sleeve = np.ones(n)
        # Match trouser weights at the hem to avoid a fixed shirt over flexing hips.
        hem = (1 - sleeve) * ramp(hip.z - z, .024 * H, .058 * H)
        torso(1 - sleeve - hem)
        add('thigh.L', hem * (x >= 0))
        add('thigh.R', hem * (x < 0))
        bend = ramp(j['elbow'].z - z, 0, .046 * H)
        palm = np.zeros(n) if hands else ramp(j['wrist'].z - z, 0, .021 * H)
        for tag, side in [('.L', x >= 0), ('.R', x < 0)]:
            a = side * sleeve
            add('upper_arm' + tag, a * (1 - bend))
            add('forearm' + tag, a * bend * (1 - palm))
            add('hand' + tag, a * palm)
    elif name in ('BaseBody', 'Trousers'):
        lower = ramp(hip.z - z, .024 * H, .058 * H)
        torso(1 - lower)
        bend = ramp(j['knee'].z - z, 0, .051 * H)
        foot = ramp(j['ankle'].z - z, .001 * H, .023 * H)
        for tag, side in [('.L', x >= 0), ('.R', x < 0)]:
            a = side * lower
            add('thigh' + tag, a * (1 - bend))
            add('shin' + tag, a * bend * (1 - foot))
            add('foot' + tag, a * foot)
    elif name in ('Shoe.L', 'Shoe.R', 'Lace.L', 'Lace.R'):
        add('foot' + name[-2:], np.ones(n))
    else:
        raise ValueError('Unmapped mesh ' + name + '. Set rig_bone for rigid parts or add a soft weight rule.')
    total = np.zeros(n)
    for key, values in w.items():
        if key not in data.bones or not data.bones[key].use_deform:
            raise ValueError('Invalid bone ' + key)
        quant = np.rint(values * 1000).astype(int)
        ids = quant.nonzero()[0]
        if not len(ids):
            continue
        group = o.vertex_groups.new(name=key)
        order = ids[np.argsort(quant[ids])]
        for batch in np.split(order, np.flatnonzero(np.diff(quant[order])) + 1):
            group.add(batch.tolist(), float(quant[batch[0]]) / 1000, 'REPLACE')
        total += quant
    if not np.isfinite(co).all() or not np.allclose(total, 1000, atol=2):
        raise ValueError('Bad weights on ' + name)
    mod = o.modifiers.new('Motion skin', 'ARMATURE')
    mod.object = rig
    mod.use_deform_preserve_volume = True
    return n


vertices = sum(len(o.data.vertices) if existing else bind(o) for o in meshes)
bones = motion_rig.roles(rig)
pose_bones = motion_rig.roles(rig, True)
finger_bones = {n for n in bones if n.startswith(hand_model.DIGITS)}
view.update()

def ramp(t, a, b):
    x = min(1, max(0, (t - a) / (b - a)))
    return x*x*(3 - 2*x)


def pulse(t, a, b, c, d):
    return ramp(t, a, b) * (1 - ramp(t, c, d))


def aim(name, dest, amount=1):
    b = bones[name]
    q = (b.tail_local - b.head_local).rotation_difference(Vector(dest))
    return Quaternion().slerp(q, amount)


def rotation(axis, deg):
    return Quaternion(axis, math.radians(deg))


def palm_frame(up, normal):
    # A fixed palm-facing reference resolves the free axial rotation of a direction vector.
    up = up.normalized()
    side = up.cross(normal)
    if side.length < 1e-5:
        raise ValueError('Degenerate palm direction. Check elbow and wrist landmarks.')
    side.normalize()
    return Matrix((side, up, side.cross(up))).transposed().to_quaternion()


# Solve one relaxed raised pose. Swing it as a unit instead of aiming the wrist
# and forearm separately through nearly antiparallel directions on every frame.
fore = bones['forearm.R']
palm = bones['hand.R']
palm_normal = (-hand_frames['.R'].col[2].normalized() if '.R' in hand_frames else
          Vector((0,-1,0)).cross(palm.tail_local-palm.head_local).normalized())
rest = palm_frame(fore.tail_local-fore.head_local, palm_normal)
raised = palm_frame(Vector((-.25,-.32,1)), Vector((0,-1,0)))
shoulder_goal = aim('upper_arm.R', (-.93,-.33,-.10))
elbow_goal = shoulder_goal.inverted() @ raised @ rest.inverted()


def pose(t):
    wave = pulse(t, 2.4, 3.36, 4.92, 5.94)
    hello = pulse(t, 1.1, 1.66, 1.8, 2.32)
    dip = pulse(t, 5.98, 6.70, 6.95, 7.84)
    breath = math.sin(t * math.pi / 2) ** 2
    swing = math.sin((t - 3.35)*math.pi*2.32) * pulse(t, 3.15, 3.46, 4.76, 5.13)
    offset = Vector((0, .031 * H * dip, -.050 * H * dip))
    rot = {'root': Quaternion(), 'pelvis': Quaternion()}
    rot['spine'] = rotation((1, 0, 0), -.95*breath + 9*dip + 3*hello)
    rot['chest'] = rot['spine'] @ rotation((0, 0, 1), -4*wave)
    rot['neck'] = rot['chest'] @ rotation((1, 0, 0), 5*hello - 4*dip)
    rot['head'] = rot['neck'] @ rotation((1, 0, 0), 10*hello - 5*dip) @ rotation((0, 1, 0), -5*wave)
    for tag, sign in [('.L', 1), ('.R', -1)]:
        a = wave if tag == '.R' else 0
        rot['clavicle'+tag] = rot['chest']
        upper = Quaternion().slerp(shoulder_goal, a)
        lift = upper @ Quaternion().slerp(elbow_goal, a)
        rot['upper_arm'+tag] = rot['chest'] @ upper
        rot['forearm'+tag] = rot['chest'] @ rotation((0,1,0), 16*swing*a) @ lift
        rot['hand'+tag] = rot['forearm'+tag] @ rotation(palm_normal, -3.5*swing*a)
        # Solve the two segments from the rest knee plane. Keep both sole transforms fixed.
        thigh, shin = 'thigh'+tag, 'shin'+tag
        start = bones[thigh].head_local.copy()
        knee = bones[shin].head_local
        ankle = bones[shin].tail_local
        axis = ankle - start - offset
        length = axis.length
        unit = axis.normalized()
        origin = start + offset
        if dip > 0:
            u, v = (knee-start).length, (ankle-knee).length
            if not abs(u-v) < length <= u+v+1e-6:
                raise ValueError('Unreachable planted ankle')
            along = (u*u - v*v + length*length)/(2*length)
            pole = Vector((sign*.07, -1, 0))
            projected = (pole - unit*pole.dot(unit)).normalized()
            rest_dir = (ankle - start).normalized()
            rest = knee - start
            residual = rest - rest_dir*rest.dot(rest_dir)
            normal = projected
            if residual.length > 1e-5:
                prev = (residual - unit*residual.dot(unit)).normalized()
                normal = prev.slerp(projected, min(1, dip*3), projected)
            target = origin + unit*along + normal*math.sqrt(max(0, u*u-along*along))
            rot[thigh] = aim(thigh, target - origin)
            rot[shin] = aim(shin, ankle - target)
        else:
            rot[thigh] = rot[shin] = Quaternion()
        rot['foot'+tag] = Quaternion()
    for role, pb in pose_bones.items():
        if role in finger_bones:
            continue
        basis = pb.bone.matrix_local.to_quaternion()
        parent = rot[canonical[pb.parent.name]] if pb.parent else Quaternion()
        local = basis.inverted() @ parent.inverted() @ rot[role] @ basis
        if pb.rotation_quaternion.dot(local) < 0:
            local.negate()
        pb.rotation_quaternion = local
        pb.keyframe_insert('rotation_quaternion', group=pb.name)
        if role == 'pelvis':
            pb.location = basis.inverted() @ offset
            pb.keyframe_insert('location', group=pb.name)


canonical = {pb.name:k for k,pb in pose_bones.items()}
sc.frame_start, sc.frame_end = 1, 192
sc.render.fps, sc.render.fps_base = 24, 1
for f, label in [(1, 'Idle'), (27, 'Nod'), (59, 'Wave R'), (145, 'Squat'), (190, 'Rest')]:
    sc.timeline_markers.new(label, frame=f)
if hands:
    sc.timeline_markers.new('Close fingers', frame=12)
    sc.timeline_markers.new('Reopen', frame=40)
for f in range(1, 193):
    sc.frame_set(f)
    t = (f-1)*8/191
    pose(t)
    hand_model.animate(rig, hand_frames, t, pulse)
rig.animation_data.action.name = '01 | Idle - Nod - Wave - Squat'
sc.frame_set(1)
hem = hem_motion.correct(sc, meshes, rig)
sc.frame_set(1)
bpy.ops.object.select_all(action='DESELECT')
rig.select_set(True)
view.objects.active = rig
# Preserve all original static files.
out.mkdir(parents=True)
info = dict(reused=existing, rig=rig.name, previous_action=previous,
            action=rig.animation_data.action.name, hem=hem,
            wardrobe=all(sc.collection.children.get(n) for n in ('BASE','OUTFIT','BOTTOM','SHOES')))
(out/'binding.json').write_text(json.dumps(info, indent=2), encoding='utf8')
if hem['status'] not in ('N/A','CLEAR','CORRECTED'):
    raise ValueError('Inspect garment crossings in binding.json. No recording was released.')
(out/'landmarks.json').write_text(json.dumps(cfg, indent=2), encoding='utf8')
print('BOUND', len(data.bones), 'bones', len(meshes), 'objects', vertices, 'vertices', flush=True)
bpy.ops.wm.save_as_mainfile(filepath=str(out/'rigged.blend'), compress=True)
