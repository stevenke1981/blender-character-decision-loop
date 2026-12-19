"""Measure garment/leg crossings on the evaluated pose and bake paired hem corrections."""
import bpy
from mathutils.bvhtree import BVHTree
from motion_rig import roles

FRAMES = (1, 148, 153, 158, 163, 169, 174, 180, 186, 192)
PREFIX = ('Coat tail','Coat seam','Black piping','Rear vent','Hem edge','Knife pleats','Skirt','Dress hem')


def layers(meshes):
    cloth, legs = [], []
    for ob in meshes:
        role = ob.get('motion_layer')
        if role not in (None,'hem','lining','leg','ignore'):
            raise ValueError('Invalid motion_layer on '+ob.name)
        if role in ('hem','lining') or (not role and ob.name.removeprefix('Ink | ').startswith(PREFIX)):
            cloth.append(ob)
        elif role == 'leg' or (not role and ob.name.startswith(('Wine tights','Trousers','BaseBody'))):
            legs.append(ob)
    return cloth, legs


def crossings(scene, cloth, legs, lining, frames=FRAMES):
    counts, inner = {}, {}
    for f in frames:
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        def tree(ob):
            # FromObject returns evaluated mesh coordinates in local space.
            if not ob.matrix_world.is_identity:
                ev = ob.evaluated_get(graph)
                return BVHTree.FromPolygons([ev.matrix_world @ v.co for v in ev.data.vertices],
                                           [p.vertices[:] for p in ev.data.polygons])
            return BVHTree.FromObject(ob, graph)
        obstacles = [tree(ob) for ob in legs]
        total = internal = 0
        for ob in cloth:
            shell = tree(ob)
            hits = sum(len(shell.overlap(leg)) for leg in obstacles)
            if ob in lining:
                internal += hits
            else:
                total += hits
        inner[str(f)] = internal
        counts[str(f)] = total
    scene.frame_set(1)
    return counts, inner


def correct(scene, meshes, rig):
    cloth, legs = layers(meshes)
    report = dict(layers=[o.name for o in cloth], obstacles=[o.name for o in legs])
    if not cloth:
        return dict(report,status='N/A')
    if not legs:
        raise ValueError('Tag leg meshes with motion_layer=leg before checking the hem.')
    # A pleated underlayer can already intersect the concealed hip at rest.
    has_coat = any(o.name.startswith('Coat tail') for o in cloth)
    lining = {o for o in cloth if o.get('motion_layer') == 'lining' or
              (has_coat and not o.get('motion_layer') and o.name.startswith('Knife pleats'))}
    if len(lining) == len(cloth):
        raise ValueError('Tag at least one outer mesh with motion_layer=hem')
    report['lining'] = [o.name for o in lining]
    before, report['lining_before'] = crossings(scene, cloth, legs, lining)
    report['before'] = before
    if max(before.values()) == 0:
        return dict(report,status='CLEAR')
    if before['1']:
        return dict(report,status='REST_INTERSECTION')
    bones = roles(rig)
    height = bones['head'].tail_local.z
    hip = bones['pelvis'].head_local.z
    keys = []
    for ob in cloth:
        keys_data = ob.data.shape_keys
        if ob.data.users > 1 or (keys_data and (not keys_data.use_relative or keys_data.animation_data)):
            raise ValueError('Resolve shared mesh or existing animated hem keys first: ' + ob.name)
        if not keys_data:
            ob.shape_key_add(name='Basis', from_mix=False)
        key = ob.shape_key_add(name='Knee clearance', from_mix=False)
        keys.append(key)
        report.setdefault("keys",{})[ob.name] = key.name
        inv = ob.matrix_world.inverted()
        for v in key.data:
            pt = ob.matrix_world @ v.co
            t = min(1.,max(0.,(.039-pt.y/height)/.1))
            w = t*t*(3-2*t)
            frac = min(1.,max(0.,((hip-pt.z)/height+.038)/.16))
            pt.y -= height*.072*frac**1.26*w
            pt.z += height*.042*frac**1.62*w
            pt.x *= 1+.041*frac*w
            v.co = inv @ pt
    pose = roles(rig, pose=True)
    for f in range(1,193):
        scene.frame_set(f)
        flex = 0.
        for side in ('.L','.R'):
            bone = pose['thigh'+side]
            local = pose['pelvis'].matrix.to_3x3().inverted() @ (bone.tail-bone.head)
            axis = bones['pelvis'].matrix_local.to_3x3() @ local
            flex = max(flex, ((bone.bone.tail_local-bone.bone.head_local).y-axis.y)/(.1355*height))
        flex = 0. if flex < .00001 else flex
        report.setdefault("flex",{})[str(f)] = min(1.,flex)
        for key in keys:
            key.value = min(1.,flex)
            key.keyframe_insert('value', frame=f)
    after, report['lining_after'] = crossings(scene, cloth, legs, lining)
    return dict(report,after=after,status='CORRECTED' if not any(after.values()) else 'REVIEW')
