"""Bridge to a verified local blender-hand-modeling module. No network or standalone generator."""
import hashlib
import os
import json
import types
from functools import lru_cache
from pathlib import Path

SOURCE = '9db6e80e8b1de39db8c62199e2050f8c3a10c3da3199704391e2499e2c9a6337'
LOCAL = Path(os.environ.get('BLENDER_HAND_MODULE') or Path(__file__).resolve().with_name('_hand_anatomy.py'))
SIDES = ('.L', '.R')
DIGITS = ('Index', 'Middle', 'Ring', 'Little', 'Thumb')


def verified(path):
    text = path.read_text(encoding='utf-8-sig')
    if hashlib.sha256(text.encode()).hexdigest() != SOURCE:
        raise ValueError('Unverified hand module revision. Review anatomy and weight compatibility before upgrading.')
    return text


@lru_cache(maxsize=1)
def module():
    if not LOCAL.is_file():
        raise FileNotFoundError('Missing project hand module. Run new_project.py with --hand-skill or restore the verified dependency.')
    api = types.ModuleType('hand_anatomy')
    exec(compile(verified(LOCAL), str(LOCAL), 'exec'), api.__dict__)
    return api


def enabled(p):
    mode = p['arm'].get('hand_mode', 'auto')
    if mode not in ('auto', 'anatomical', 'legacy'):
        raise ValueError('hand_mode must be auto, anatomical or legacy')
    return mode == 'anatomical' or (mode == 'auto' and LOCAL.is_file())


SURFACE = 'continuous-3'
CAP = range(223, 236)


def round_web(raw, shape):
    """Ease the thenar fold into the first web. Local coordinates in mm."""
    points, _, weights = raw[:3]
    # Widen the web and carry it towards the proximal thumb. Spread flexion
    # across the saddle instead of pivoting the entire web with the first bone.
    targets = {
        79: (29, 8, -2), 110: (32, 27, -14), 111: (32, 27, 7),
        141: (36, 49, -12), 142: (40, 57, -5), 143: (36, 49, 6),
        173: (37, 66, -11), 174: (39, 66, -2), 175: (37, 66, 7),
        633: (41, 43, -17), 636: (43, 16, -8), 639: (41, 43, 0), 640: (42, 52, -7),
        641: (45, 43, -17), 647: (46, 44, -1), 648: (45, 50, -8),
        649: (46, 45, -18), 655: (50, 46, -3), 656: (48, 51, -9),
    }
    for i, (x,y,z) in targets.items():
        points[i].xyz = x*shape.get('breadth', 1.), y, z*shape.get('depth', 1.)
    for i, flex in ((142,.23), (640,.45), (648,.66), (656,.82)):
        weights[i] = {'Hand':1-flex, 'Thumb.1':flex}


def sculpt_palm(raw, shape, thenar=True):
    # Volar rows run from the little finger to the thumb. Keep the finger
    # webs and the first web fixed. Blend the two pads across a shallow bowl.
    points = raw[0]
    depth = shape.get('depth', 1.)
    for offset, width, thick in ((0, 29.1/28, 1.055), (32, 25.6/27.8, .96), (64, .982, 1.)):
        for v in points[offset:offset+32]:
            v.x *= width
            v.z *= thick
    rows = {
        32:  (9.2,11.6,13.2,14.2,14.9,15.2,15.4,15.6,15.6,15.7,15.6,15.2,14.4,13.0,10.1),
        64:  (9.7,12.9,15.0,16.2,16.6,16.8,16.9,17.1,17.5,18.0,18.4,18.5,18.0,16.5,13.1),
        96:  (9.3,13.6,16.8,18.3,18.6,18.1,17.5,17.5,18.2,19.5,20.8,21.4,20.9,18.9,14.0),
        127: (8.0,12.3,15.2,16.4,16.4,15.8,15.3,15.1,15.6,16.8,18.2,18.7,17.9,15.4,12.0),
        159: (9.4,13.9,15.0,15.2,15.5,16.0,15.9,15.8,16.0,16.5,16.5,16.4,16.0,14.4,11.0),
    }
    for row, values in rows.items():
        for j, z in enumerate(values):
            points[row+j].z = -z * depth
    if thenar:
        # Low, rounded thenar pad with a diagonal axis toward the base of the thumb.
        # Leave the centre of the palm, wrist, and first web intact.
        from math import exp
        for row in (64, 96, 127):
            for v in points[row+7:row+14]:
                x = v.x / shape.get('breadth', 1.)
                centre = 20.5 + .22*(v.y-28)
                pad = exp(-((x-centre)/14.5)**2 - ((v.y-28)/21.)**2)
                v.z -= 1.26*depth*pad


def extend_arm(raw, rings, origin, basis):
    """Continue the original 32 vertices with quads. Move the wrist cap to the shoulder."""
    from mathutils import Vector
    pts, faces, _, mats, _, tags = raw
    inv = basis.inverted()
    prev = list(range(32))
    for ring in reversed(rings):
        row = list(range(len(pts), len(pts)+32))
        pts.extend(inv @ (Vector(v)-origin) for v in ring)
        for j in range(32):
            faces.append([prev[j-1], prev[j], row[j], row[j-1]])
            mats.append(0)
            tags.append('Arm')
        prev = row
    for j, i in enumerate(CAP, 1):
        pts[i] = (pts[prev[j]] + pts[prev[30-j]])*.5
    for k in range(188, 216):
        assert all(i < 32 or i in CAP for i in faces[k])
        faces[k] = [prev[i] if i < 32 else i for i in faces[k]]


def fingerprint(mesh):
    from array import array
    h = hashlib.sha256()
    for items, key, code, length in ((mesh.vertices,'co','f',3), (mesh.loops,'vertex_index','i',1)):
        buf = array(code, [0]) * (len(items)*length)
        items.foreach_get(key, buf)
        h.update(buf.tobytes())
    return h.hexdigest()


def create(p, side, world, linear, arm_rings):
    import bpy
    from mathutils import Matrix, Vector
    arm, colors = p['arm'], p['color']
    api = module()
    shape = arm.get('hand_shape', {})
    raw = api.generate(**shape)
    def point(r):
        return Vector(world([side*r[0], r[1], r[2]]))
    wrist = point(arm['bones'][-1])
    distal = (point(arm['palm'][-1]) - wrist).normalized()
    radial = Vector((0, -1, 0))
    radial = (radial - distal * distal.dot(radial)).normalized()
    dorsal = radial.cross(distal) * side
    # The tip includes the rounded end beyond the last joint.
    length = (point(arm['fingers'][1][-1]) - wrist).length
    scale = length / max(v.length for v in raw[0])
    basis = Matrix((radial, distal, dorsal)).transposed() * scale
    if not (0.0001 <= scale <= .01 and basis.determinant() * side > 0 and dorsal.x * side > 0):
        raise ValueError('Check wrist, distal axis, dorsal normal and character scale')
    tag = '.L' if side == 1 else '.R'
    rgb = linear(colors['skin'])
    skin = api.material('Palm' + tag, rgb, .52)
    nail = linear(colors['nail']) if arm.get('nails', True) else rgb
    import numpy as np
    round_web(raw, shape)
    sculpt_palm(raw, shape)
    rings = arm_rings(np.array([tuple(wrist + basis @ v) for v in raw[0][:64]]), scale)
    extend_arm(raw, rings, wrist, basis)
    ob = api.anatomy_mesh(raw, basis, wrist, tag, skin, nail_color=nail)
    smooth = ob.modifiers.new('Continuous surface', 'SUBSURF')
    smooth.levels = smooth.render_levels = 1
    # Each nail bed ends in two dorsal faces. The neighbouring distal strip
    # follows the curved surface, including the thumb's axial rotation.
    tip = linear(colors.get('nail_tip', '#FFF2E2')) if arm.get('nails', True) else rgb
    ob.data.materials.append(api.material('Nail edge'+tag, tip, .30))
    for i, kind in enumerate(raw[3]):
        if kind == 2 and raw[3][i+8] != 2:
            assert raw[5][i] == raw[5][i+8]
            ob.data.polygons[i+8].material_index = 2
    from palm_detail import bake
    bake(ob, raw, shape, rgb)
    smooth.uv_smooth = 'NONE'
    ob['show_nails'] = arm.get('nails', True)
    # Workbench uses vertex colours in this template. Preserve curved nail faces.
    layer = ob.data.color_attributes.new(name='Col', type='FLOAT_COLOR', domain='CORNER')
    for face in ob.data.polygons:
        color = (rgb, nail, tip)[face.material_index]
        for i in face.loop_indices:
            layer.data[i].color = (*color, 1.)
    ob['hand_setup'] = json.dumps(dict(source=SOURCE, side=tag, origin=list(wrist),
                                       basis=[list(r) for r in basis], shape=shape,
                                       surface=SURFACE, rest=fingerprint(ob.data)))
    stats = api.audit(ob)
    if stats['vertices'] != 722+32*len(rings) or stats['quads'] != 720+32*len(rings) or api.overlap_count(ob.data):
        raise ValueError('Unexpected hand topology or UV overlap ' + tag)
    print('HAND', tag, stats, flush=True)
    return ob, scale


def describe(ob):
    from mathutils import Matrix, Vector
    meta = json.loads(ob['hand_setup'])
    tag = meta['side']
    origin, basis = Vector(meta['origin']), Matrix(meta['basis'])
    if meta['source'] != SOURCE or tag not in SIDES or ob.name != 'Hand' + tag:
        raise ValueError('Mismatched hand name, side or geometry version')
    if basis.determinant() * (1 if tag == '.L' else -1) <= 0:
        raise ValueError('Unexpected mirrored hand')
    raw = module().generate(**meta['shape'])
    if 'surface' in meta:
        if meta['surface'] not in ('continuous-1', 'continuous-2', SURFACE) or fingerprint(ob.data) != meta['rest'] or not ob.matrix_world.is_identity:
            raise ValueError('Changed arm or hand geometry. Rebuild or remap before binding.')
        round_web(raw, meta['shape'])
        if meta['surface'] != 'continuous-1':
            sculpt_palm(raw, meta['shape'], meta['surface'] == SURFACE)
    elif len(ob.data.vertices) != len(raw[0]) or any(
            (ob.matrix_world @ v.co - (origin + basis @ ref)).length > 1.e-6
            for v, ref in zip(ob.data.vertices, raw[0])):
        raise ValueError('Hand topology or rest coordinates changed. Remap weights before binding.')
    return tag, origin, basis, raw


def pair(meshes):
    hands = [o for o in meshes if 'hand_setup' in o]
    if hands and (len(hands) != 2 or {o.name for o in hands} != {'Hand.L', 'Hand.R'}):
        raise ValueError('Expected both matching anatomical hands')
    return hands


def map_name(name, tag):
    return {'Forearm': 'forearm', 'Hand': 'hand'}.get(name, name) + tag


def attach_bones(ob, data):
    tag, origin, basis, raw = describe(ob)
    eb = data.edit_bones
    if (eb['hand'+tag].head - origin).length > 1.e-5:
        raise ValueError('Rest wrist does not match the hand root')
    for name, (a, b, parent) in raw[4].items():
        bone = eb.new(name + tag)
        bone.head, bone.tail = origin + basis @ a, origin + basis @ b
        bone.parent = eb[map_name(parent, tag)]
        bone.align_roll(basis.col[2])
    return tag, basis, {name + tag for name in raw[4]}


def bind(ob, rig):
    tag, _, _, raw = describe(ob)
    joined = 'surface' in json.loads(ob['hand_setup'])
    elbow = rig.data.bones['forearm'+tag].head_local
    height = rig.data.bones['head'].tail_local.z
    for index, vertex in enumerate(ob.data.vertices):
        if joined and (index in CAP or index >= len(raw[2])):
            t = max(0., min(1., .5 + (elbow.z - vertex.co.z)/(.092*height)))
            flex = t*t*(3-2*t)
            row = {'upper_arm': 1-flex, 'forearm': flex}
        else:
            row = raw[2][index]
        for key, value in row.items():
            if not value: continue
            name = map_name(key, tag)
            if name not in rig.data.bones:
                raise ValueError('Missing ' + name)
            group = ob.vertex_groups.get(name) or ob.vertex_groups.new(name=name)
            group.add([index], value/sum(row.values()), 'REPLACE')
    skin = ob.modifiers.new('Finger skin', 'ARMATURE')
    skin.object = rig
    if joined:
        ob.modifiers.move(len(ob.modifiers)-1, 0)
    return module().audit(ob)['vertices']


def animate(rig, frames, t, pulse):
    # Light grasp, thumb following the four fingers. Reopen to wave.
    for side, basis in frames.items():
        shift = .13 if side == '.L' else 0.
        curl = pulse(t, .42+shift, 1.38+shift, 1.66+shift, 2.31+shift)
        thumb = pulse(t, .68+shift, 1.51+shift, 1.62+shift, 2.12+shift)
        module().posture(rig, side, basis, (52*curl, 58*curl, 30*curl, 16*thumb, 6*thumb))
        for digit in DIGITS:
            for k in (1, 2, 3):
                pb = rig.pose.bones[f'{digit}.{k}{side}']
                pb.keyframe_insert('rotation_quaternion', group=digit+side)


class HandCheck:
    """Measure fingertip motion relative to the palm, independent of arm and wrist movement."""
    def __init__(self, hand, rig):
        self.hand = hand
        self.rig = rig
        tag, _, _, raw = describe(hand)
        self.tag = tag
        self.stats = module().audit(hand)
        self.stats['uv_overlaps'] = module().overlap_count(hand.data)
        self.stats['intersection_frames'] = []
        self.stats['peak_travel_mm'] = dict.fromkeys(DIGITS, 0.)
        from mathutils.kdtree import KDTree
        import bpy
        self.joined = 'surface' in json.loads(hand['hand_setup'])
        self.stats['shared_wrist'] = self.joined
        if json.loads(hand['hand_setup']).get('surface') in ('continuous-2', SURFACE):
            nodes = hand.data.materials[0].node_tree.nodes
            shader = next(node for node in nodes if node.type == 'BSDF_PRINCIPLED')
            link = next(iter(shader.inputs['Base Color'].links), None)
            img = getattr(link.from_node, 'image', None) if link else None
            if not img or not img.packed_file or tuple(img.size) != (2048,2048):
                raise ValueError('Missing packed palm colour map ' + tag)
            self.stats['palm_texture'] = list(img.size)
            # Signed depth in the palm frame before deformation, normalized for hand size.
            meta = json.loads(hand['hand_setup'])
            from mathutils import Matrix, Vector
            inv = Matrix(meta['basis']).inverted()
            co = [inv @ (hand.matrix_world @ v.co - Vector(meta['origin'])) for v in hand.data.vertices[:159]]
            depth = max(co[i+7].z - min(v.z for v in co[i+2:i+13]) for i in (96,127))
            self.stats['palm_relief_mm'] = depth * Matrix(meta['basis']).col[2].length * 1000
            self.stats['forearm_wrist_ratio'] = (co[15]-co[31]).length / (co[47]-co[63]).length
            if depth > 5*meta['shape'].get('depth',1.) or self.stats['forearm_wrist_ratio'] < 1.05:
                raise ValueError('Inspect palm depth and wrist taper ' + tag)
        if self.joined:
            # Every wrist edge must join one palm and one arm quad.
            ring = {tuple(sorted((i,(i+1)%32))): set() for i in range(32)}
            for f in hand.data.polygons:
                for edge in f.edge_keys:
                    if edge in ring:
                        ring[edge].add(f.index >= len(raw[1]))
            if any(s != {True,False} for s in ring.values()):
                raise ValueError('Wrist is not a shared loop ' + tag)
        else:
            self.arm = bpy.context.scene.objects['Arm'+tag]
            tree = KDTree(len(self.arm.data.vertices))
            for v in self.arm.data.vertices:
                tree.insert(self.arm.matrix_world @ v.co, v.index)
            tree.balance()
            self.rim = [tree.find(hand.matrix_world @ v.co)[1] for v in hand.data.vertices[:32]]
            if len(set(self.rim)) != 32:
                raise ValueError('Unmatched wrist ring ' + tag)
        self.stats['max_wrist_gap_mm'] = 0.
        colors = [tuple(m.diffuse_color)[:3] for m in hand.data.materials[:3] if m]
        distinct = len(colors) == 3 and all(
            max(abs(a-b) for a,b in zip(colors[i], colors[j])) > .02
            for i,j in ((0,1), (0,2), (1,2)))
        self.stats['visible_nail_materials'] = bool(hand.get('show_nails') and distinct)
        self.stats['nail_faces'] = {}
        self.tips = {}
        for digit in DIGITS:
            patch = [f.material_index for f in hand.data.polygons if f.index < len(raw[5]) and raw[5][f.index] == digit]
            self.stats['nail_faces'][digit] = [patch.count(1), patch.count(2)]
            key = digit + '.3' + tag
            if not rig.pose.bones.get(key) or not hand.vertex_groups.get(key):
                raise ValueError('Missing finger chain or weights ' + key)
            # The cap centre is the last generated vertex of each digit.
            self.tips[digit] = max(i for i, w in enumerate(raw[2]) if digit+'.3' in w)
        self.start = {}

    def sample(self, f, depsgraph):
        ev = self.hand.evaluated_get(depsgraph)
        mesh = ev.data
        if not self.joined:
            arm = self.arm.evaluated_get(depsgraph)
            gap = max((ev.matrix_world @ mesh.vertices[i].co -
                       arm.matrix_world @ arm.data.vertices[j].co).length for i,j in enumerate(self.rim))
            self.stats['max_wrist_gap_mm'] = max(self.stats['max_wrist_gap_mm'], gap*1000)
        if module().collisions(mesh):
            self.stats['intersection_frames'].append(f)
        name = json.loads(self.rig.get('motion_roles', '{}')).get('hand'+self.tag, 'hand'+self.tag)
        palm = self.rig.matrix_world @ self.rig.pose.bones[name].matrix
        local = palm.inverted() @ ev.matrix_world
        for name, i in self.tips.items():
            tip = local @ mesh.vertices[i].co
            rest = self.start.setdefault(name, tip)
            travel = (tip-rest).length * 1000
            peak = self.stats['peak_travel_mm']
            peak[name] = max(peak[name], round(travel, 3))

    def passed(self, allow_hidden_nails=False):
        return (not self.stats['intersection_frames'] and not self.stats['uv_overlaps']
                and self.stats['max_wrist_gap_mm'] < .1
                and (allow_hidden_nails or self.stats['visible_nail_materials'])
                and all(n == [6, 2] for n in self.stats['nail_faces'].values())
                and min(self.stats['peak_travel_mm'].values()) > 2)
