"""Validate and reuse compatible FK rigs. Keep original names, weights and prior Actions."""
import json
from mathutils import Matrix
import hand_model


def unique_rig(scene):
    rigs = [o for o in scene.objects if o.type == 'ARMATURE' and not o.get('stage')]
    if len(rigs) != 1:
        raise ValueError(f'Expected one character armature, found {len(rigs)}. Isolate the character first.')
    return rigs[0]


def roles(rig, pose=False):
    bones = rig.pose.bones if pose else rig.data.bones
    names = json.loads(rig.get('motion_roles', '{}'))
    return {k: bones[v] for k, v in names.items()} if names else {b.name:b for b in bones}


def reuse(scene, meshes, hands, mapping):
    rig = unique_rig(scene)
    if rig.matrix_world != Matrix.Identity(4) or rig.parent or rig.data.pose_position != 'POSE':
        raise ValueError('Use a pose-enabled FK rig at the world origin, identity transform, facing -Y.')
    parents = {'root':None, 'pelvis':'root', 'spine':'pelvis', 'chest':'spine', 'neck':'chest', 'head':'neck'}
    for tag in hand_model.SIDES:
        for chain in [('chest','clavicle','upper_arm','forearm','hand'), ('pelvis','thigh','shin','foot')]:
            for i, child in enumerate(chain[1:]):
                parents[child+tag] = chain[i] + (tag if i else '')
    frames = {}
    for hand in hands:
        tag, _, frame, raw = hand_model.describe(hand)
        frames[tag] = frame
        for digit, (_, _, parent) in raw[4].items():
            parents[digit+tag] = hand_model.map_name(parent, tag)
    if not isinstance(mapping,dict) or not all(isinstance(v,str) for v in mapping.values()):
        raise ValueError('Expected --map to contain a JSON object with bone names')
    names = {k:mapping.get(k,k) for k in parents}
    if set(mapping)-parents.keys() or any(names[k]!=k for k in names if k.startswith(hand_model.DIGITS)):
        raise ValueError('Map only the 20 body roles. Anatomical finger names must match the companion.')
    missing = set(names.values()) - set(rig.data.bones.keys())
    extra = set(rig.data.bones.keys()) - set(names.values())
    if missing or extra or len(set(names.values())) != len(names):
        raise ValueError(f'Incompatible rig. Missing {sorted(missing)}, extra {sorted(extra)}. Check --map.')
    for role, actual in names.items():
        pb = rig.pose.bones[actual]
        if (pb.parent.name if pb.parent else None) != names.get(parents[role]) or pb.constraints:
            raise ValueError('Unexpected parent or constraint on ' + actual)
    for mesh in meshes:
        skins = [m for m in mesh.modifiers if m.type=='ARMATURE']
        if (len(skins)!=1 or skins[0].object!=rig or not skins[0].show_render or
                not skins[0].show_viewport or not skins[0].use_vertex_groups):
            raise ValueError('Expected one enabled skin on ' + mesh.name)
    ad = rig.animation_data
    if rig.constraints or (ad and (ad.drivers or any(not t.mute for t in ad.nla_tracks))):
        raise ValueError('Bake or isolate constraints, drivers and active NLA tracks on a copy first.')
    rig['motion_roles'] = json.dumps(names)
    bones = roles(rig)
    landmarks = {key:list(bones[role].head_local) for key,role in {
        'hip':'thigh.L','knee':'shin.L','ankle':'foot.L','shoulder':'upper_arm.L',
        'elbow':'forearm.L','wrist':'hand.L','neck':'neck'}.items()}
    for key,role in [('toe','foot.L'),('hand','hand.L'),('crown','head')]:
        landmarks[key] = list(bones[role].tail_local)
    previous = ad.action if ad else None
    if previous:
        previous.use_fake_user = True
        ad.action = None
    for pb in rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.matrix_basis = Matrix.Identity(4)
    return rig, frames, landmarks, previous.name if previous else None


def contacts(meshes, rig):
    # Identify sole/heel meshes from foot weights and the ground band, independent of object names.
    feet = {roles(rig)['foot'+s].name for s in hand_model.SIDES}
    result = []
    for ob in meshes:
        ids = {g.index for g in ob.vertex_groups if g.name in feet}
        if ids and any((ob.matrix_world @ v.co).z < .008 and
                       any(g.group in ids and g.weight > .5 for g in v.groups) for v in ob.data.vertices):
            result.append(ob)
    return result
