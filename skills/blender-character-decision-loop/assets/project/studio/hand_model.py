"""Bridge to a verified local blender-hand-modeling module. No network or standalone generator."""
import hashlib
import json
import types
from functools import lru_cache
from pathlib import Path

SOURCE = '9db6e80e8b1de39db8c62199e2050f8c3a10c3da3199704391e2499e2c9a6337'
LOCAL = Path(__file__).resolve().with_name('_hand_anatomy.py')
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


def sharp_ring(mesh, first):
    for edge in mesh.edges:
        a, b = edge.vertices
        if first <= a < first+32 and first <= b < first+32:
            edge.use_edge_sharp = True


def create(p, side, world, linear):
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
    ob = api.anatomy_mesh(raw, basis, wrist, tag, skin, nail_color=nail)
    sharp_ring(ob.data, 0)
    # Each nail bed ends in two dorsal faces. The neighbouring distal strip
    # follows the curved surface, including the thumb's axial rotation.
    tip = linear(colors.get('nail_tip', '#FFF2E2')) if arm.get('nails', True) else rgb
    ob.data.materials.append(api.material('Nail edge'+tag, tip, .30))
    for i, kind in enumerate(raw[3]):
        if kind == 2 and raw[3][i+8] != 2:
            assert raw[5][i] == raw[5][i+8]
            ob.data.polygons[i+8].material_index = 2
    ob['show_nails'] = arm.get('nails', True)
    # Workbench uses vertex colours in this template. Preserve curved nail faces.
    layer = ob.data.color_attributes.new(name='Col', type='FLOAT_COLOR', domain='CORNER')
    for face in ob.data.polygons:
        color = (rgb, nail, tip)[face.material_index]
        for i in face.loop_indices:
            layer.data[i].color = (*color, 1.)
    ob['hand_setup'] = json.dumps(dict(source=SOURCE, side=tag, origin=list(wrist),
                                       basis=[list(r) for r in basis], shape=shape))
    stats = api.audit(ob)
    if stats['vertices'] != 722 or stats['quads'] != 720 or api.overlap_count(ob.data):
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
    if len(ob.data.vertices) != len(raw[0]) or any(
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
    for index, row in enumerate(raw[2]):
        for key, value in row.items():
            name = map_name(key, tag)
            if name not in rig.data.bones:
                raise ValueError('Missing ' + name)
            group = ob.vertex_groups.get(name) or ob.vertex_groups.new(name=name)
            group.add([index], value/sum(row.values()), 'REPLACE')
    ob.modifiers.new('Finger skin', 'ARMATURE').object = rig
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
            patch = [f.material_index for f in hand.data.polygons if raw[5][f.index] == digit]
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
        arm = self.arm.evaluated_get(depsgraph)
        gap = max((ev.matrix_world @ mesh.vertices[i].co -
                   arm.matrix_world @ arm.data.vertices[j].co).length for i,j in enumerate(self.rim))
        self.stats['max_wrist_gap_mm'] = max(self.stats['max_wrist_gap_mm'], gap*1000)
        if module().collisions(mesh):
            self.stats['intersection_frames'].append(f)
        palm = self.rig.matrix_world @ self.rig.pose.bones['hand'+self.tag].matrix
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
