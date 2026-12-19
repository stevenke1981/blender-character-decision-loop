"""Reopen the rig, sample the skinned objects and evaluate contact and motion on every frame."""
import json
import math
import hashlib
import sys
from pathlib import Path
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hand_model

sc = bpy.context.scene
src = Path(bpy.data.filepath)
dest = src.parent
if not bpy.app.background or src.name != 'rigged.blend':
    raise RuntimeError('Reopen rigged.blend in a dedicated background session.')
with src.open('rb') as stream:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(chunk)
import motion_rig
rig = motion_rig.unique_rig(sc)
bones = motion_rig.roles(rig, True)
hands = hand_model.pair(sc.objects)
checks = [hand_model.HandCheck(o, rig) for o in hands]
options = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
allow_hidden = '--allow-hidden-nails' in options
assert rig.animation_data.action and len(bones) == 20 + 19 * len(hands)
assert (sc.frame_start, sc.frame_end, sc.render.fps, sc.render.fps_base) == (1, 192, 24, 1)
objs = [o for o in sc.objects if o.type == 'MESH' and not o.get('stage')]
vertices = 0
for o in objs:
    assert any(m.type == 'ARMATURE' and m.object == rig for m in o.modifiers), o.name
    deform = {g.index for g in o.vertex_groups
              if g.name in rig.data.bones and rig.data.bones[g.name].use_deform}
    for v in o.data.vertices:
        total = sum(g.weight for g in v.groups if g.group in deform)
        assert abs(total-1) < .0021, (o.name, v.index)
    vertices += len(o.data.vertices)
feet = motion_rig.contacts(objs, rig)
assert feet, 'Missing contact geometry'


def coords(o, dg):
    obj = o.evaluated_get(dg)
    pts = np.empty(len(obj.data.vertices)*3, np.float32)
    obj.data.vertices.foreach_get('co', pts)
    mat = np.array(obj.matrix_world)
    return pts.reshape(-1, 3) @ mat[:3, :3].T + mat[:3, 3]


def sample(o, dg):
    obj = o.evaluated_get(dg)
    vs = obj.data.vertices
    return [tuple(obj.matrix_world @ vs[i].co) for i in range(0, len(vs), max(1, len(vs)//12))]


# The preview orbits the hand. Measure the rig itself, independently of that camera.
wrists = {side: dict(wrist_step_deg=0., roll_deg=0., bend_deg=0., forearm_step_deg=0.)
          for side in hand_model.SIDES}
previous = {}


def angle(q):
    return math.degrees(2*math.acos(min(1., abs(q.normalized().w))))


def sample_wrist(side):
    hand, arm = bones['hand'+side], bones['forearm'+side]
    # Pose relative to the forearm, expressed in the hand's rest frame (+Y along the bone).
    local = (hand.bone.matrix_local.inverted() @ arm.bone.matrix_local @
             arm.matrix.inverted() @ hand.matrix).to_quaternion()
    fore = arm.matrix.to_quaternion()
    prev, prev_fore = previous.get(side, (local, fore))
    previous[side] = (local, fore)
    swing, twist = local.to_swing_twist('Y')
    stats = wrists[side]
    stats['roll_deg'] = max(stats['roll_deg'], abs(math.degrees(twist)))
    stats['bend_deg'] = max(stats['bend_deg'], angle(swing))
    stats['wrist_step_deg'] = max(stats['wrist_step_deg'], angle(prev.rotation_difference(local)))
    stats['forearm_step_deg'] = max(stats['forearm_step_deg'], angle(prev_fore.rotation_difference(fore)))


track, mats, slip, lowest, highest = [], [], 0, 1e6, -1e6
for f in range(1, 193):
    sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    for side in wrists:
        sample_wrist(side)
    for check in checks:
        check.sample(f, dg)
    mats.append([tuple(bones[n].head) for n in ('hand.R', 'pelvis', 'shin.L', 'shin.R')] + [tuple(bones['head'].tail)])
    if f == 1:
        anchors = []
        all_pts = [(ob, coords(ob, dg)) for ob in feet]
        floor = min(pts[:,2].min() for _, pts in all_pts)
        contact = set()
        for ob, pts in all_pts:
            at = np.flatnonzero(pts[:,2] < floor+.003)
            if not len(at):
                continue
            contact.update(np.sign(pts[at,0]).tolist())
            anchors.append((ob, at[::max(1,len(at)//64)], pts[at[::max(1,len(at)//64)]]))
        assert {-1, 1} <= contact, 'Expected both soles to touch the same floor'
    for ob, ids, start in anchors:
        obj = ob.evaluated_get(dg)
        pts = np.array([tuple(obj.matrix_world @ obj.data.vertices[int(i)].co) for i in ids])
        slip = max(slip, np.linalg.norm(pts - start, axis=1).max())
        lowest, highest = min(lowest, pts[:,2].min()), max(highest, pts[:,2].min())
    track.append([v for ob in objs for v in sample(ob, dg)])
track, mats = np.asarray(track), np.asarray(mats)
assert np.isfinite(track).all() and np.isfinite(mats).all()
def delta(a, b):
    return float(np.max(np.linalg.norm(a-b, axis=-1)))
metrics = dict(file=src.name, sha256=digest.hexdigest(), bones=len(bones), meshes=len(objs), vertices=vertices, frames=len(track),
               slip_mm=round(1000*float(slip), 4), min_z_mm=round(1000*float(lowest), 3),
               max_z_mm=round(1000*float(highest), 3), loop_error_mm=round(1000*delta(track[0],track[-1]),4),
               wrist_rise_m=float(np.ptp(mats[:,0,2])), pelvis_drop_m=float(np.ptp(mats[:,1,2])),
               nod_m=delta(mats[26:56,4],mats[0,4]), peak_step_m=delta(track[1:],track[:-1]),
               mesh_travel_m=delta(track,track[0]))
passed = (slip < .001 and abs(lowest)<.006 and abs(highest)<.006 and metrics['loop_error_mm'] < 1 and
          metrics['wrist_rise_m'] > .15 and metrics['pelvis_drop_m'] > .035 and metrics['nod_m'] > .02 and
          metrics['mesh_travel_m'] > .12 and metrics['peak_step_m'] < .12)
metrics['wrists'] = wrists
metrics['contact_meshes'] = [o.name for o in feet]
# Limits for this 24 fps wave test, not anatomical limits on other actions.
passed = passed and all(w['roll_deg'] < 8 and w['bend_deg'] < 12 and
                        w['wrist_step_deg'] < 3 and w['forearm_step_deg'] < 15 for w in wrists.values())
metrics['hands'] = {c.tag: c.stats for c in checks}
metrics['allow_hidden_nails'] = allow_hidden
passed = passed and all(c.passed(allow_hidden) for c in checks)
import hem_motion
cloth, legs = hem_motion.layers(objs)
if cloth:
    hem = json.loads((dest/'binding.json').read_text(encoding='utf8'))['hem']
    lining = {sc.objects[n] for n in hem['lining']}
    outer, inner = hem_motion.crossings(sc, cloth, legs, lining, [1,*range(143,193)])
    metrics['hem'] = dict(outer=outer, lining=inner, lining_review=any(inner.values()))
    passed = passed and bool(legs) and not any(outer.values())
metrics['status'] = 'PASS' if passed else 'FAIL'
print(metrics, flush=True)
(dest/'motion-check.json').write_text(json.dumps(metrics,indent=2), encoding='utf8')
if not passed:
    raise ValueError('Inspect wrist rotations, hand diagnostics, contact, movement and loop closure before recording.')
