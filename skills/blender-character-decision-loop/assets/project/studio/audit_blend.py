"""Reopen a saved .blend file and audit geometry, drivers, external paths, and static camera invariance.

Usage:
  blender -b --factory-startup --disable-autoexec head.blend --python-exit-code 1 -P audit_blend.py -- [--out audit.json] [--static-orbit] [--frame 1]
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    parser = argparse.ArgumentParser(description='Read-only health audit for a saved Blender file.')
    parser.add_argument('--out', type=Path, help='Optional path for the JSON audit report.')
    parser.add_argument('--frame', type=int, default=1, help='Frame index to evaluate.')
    parser.add_argument('--static-orbit', action='store_true', help='Verify evaluated meshes stay invariant while orbiting the camera.')
    parser.add_argument('--tolerance', type=float, default=1e-5, help='Max allowed vertex/matrix drift for --static-orbit (meters).')
    parser.add_argument('--allow-external', action='store_true', help='Report unpacked external paths without failing.')
    return parser.parse_args(argv)


def invalid_drivers():
    node_trees = [m.node_tree for m in bpy.data.materials if m.node_tree]
    blocks = [*bpy.data.objects, *bpy.data.shape_keys, *bpy.data.node_groups, *node_trees, *bpy.data.scenes]
    found = []
    for block in blocks:
        anim = getattr(block, 'animation_data', None)
        if not anim:
            continue
        for fcurve in anim.drivers:
            if not (fcurve.is_valid and fcurve.driver.is_valid):
                found.append({'owner': block.name, 'data_path': fcurve.data_path})
    return found


def visible_meshes(scene):
    return [obj for obj in scene.objects if obj.type == 'MESH' and not obj.hide_render]


def snapshot_meshes(meshes):
    dg = bpy.context.evaluated_depsgraph_get()
    snap = {}
    nonfinite = []
    for obj in meshes:
        ev = obj.evaluated_get(dg)
        verts = ev.data.vertices
        coords = np.empty(len(verts) * 3, dtype=np.float32)
        verts.foreach_get('co', coords)
        if not np.all(np.isfinite(coords)):
            nonfinite.append(obj.name)
        mat = np.array(ev.matrix_world, dtype=np.float64)
        snap[obj.name] = (coords, mat)
    return snap, nonfinite


def check_static_orbit(scene, meshes, base_snap, tolerance):
    created = scene.camera is None
    if created:
        cam_data = bpy.data.cameras.new('AuditCam')
        cam_obj = bpy.data.objects.new('AuditCam', cam_data)
        scene.collection.objects.link(cam_obj)
        scene.camera = cam_obj
    else:
        cam_obj = scene.camera
        cam_obj.animation_data_clear()
        cam_obj.constraints.clear()
        cam_obj.parent = None
        cam_obj.data = cam_obj.data.copy()
        cam_obj.data.animation_data_clear()

    # Compute a rough framing center from evaluated bounding boxes
    centers = [obj.matrix_world @ Vector(corner) for obj in meshes for corner in obj.bound_box]
    center = sum(centers, Vector((0.0, 0.0, 0.0))) / len(centers) if centers else Vector((0.0, 0.0, 0.0))
    span = max((max(c[i] for c in centers) - min(c[i] for c in centers) for i in range(3)), default=1.0)
    dist = max(span * 3.0, 1.0)

    max_vert_drift = 0.0
    max_mat_drift = 0.0
    drifted = []
    for yaw_deg in (0.0, 45.0, 90.0, 180.0, 270.0):
        q = math.radians(yaw_deg)
        direction = Vector((math.sin(q), -math.cos(q), 0.0))
        cam_obj.location = center + direction * dist
        cam_obj.rotation_mode = 'QUATERNION'
        cam_obj.rotation_quaternion = (-direction).to_track_quat('-Z', 'Y')
        bpy.context.view_layer.update()
        cur_snap, cur_nonfinite = snapshot_meshes(meshes)
        if cur_nonfinite:
            drifted.append({'yaw': yaw_deg, 'nonfinite': cur_nonfinite})
            continue
        for name, (base_co, base_mat) in base_snap.items():
            cur_co, cur_mat = cur_snap[name]
            if cur_co.shape != base_co.shape:
                drifted.append({'yaw': yaw_deg, 'object': name, 'reason': 'vertex_count_changed'})
                continue
            v_drift = float(np.max(np.abs(cur_co - base_co))) if cur_co.size else 0.0
            m_drift = float(np.max(np.abs(cur_mat - base_mat)))
            max_vert_drift = max(max_vert_drift, v_drift)
            max_mat_drift = max(max_mat_drift, m_drift)
            if v_drift > tolerance or m_drift > tolerance:
                drifted.append({'yaw': yaw_deg, 'object': name, 'vert_drift': v_drift, 'mat_drift': m_drift})
    return {
        'checked': True,
        'tolerance': tolerance,
        'max_vert_drift': max_vert_drift,
        'max_mat_drift': max_mat_drift,
        'drifted': drifted,
    }


def split_external_paths():
    local_root = Path(bpy.utils.resource_path('LOCAL')).resolve()
    builtin_assets = []
    external = []
    for raw in sorted(set(str(p) for p in bpy.utils.blend_paths(absolute=True, packed=False))):
        resolved = Path(raw).resolve()
        try:
            resolved.relative_to(local_root)
            builtin_assets.append(str(resolved))
        except ValueError:
            external.append(str(resolved))
    return external, builtin_assets


def main():
    args = parse_args()
    if not bpy.data.filepath:
        raise RuntimeError('Load a saved .blend file before running audit_blend.py.')
    scene = bpy.context.scene
    scene.frame_set(args.frame)
    bpy.context.view_layer.update()

    meshes = visible_meshes(scene)
    base_snap, nonfinite = snapshot_meshes(meshes)
    drivers = invalid_drivers()
    external_paths, builtin_paths = split_external_paths()
    orbit = check_static_orbit(scene, meshes, base_snap, args.tolerance) if args.static_orbit else {'checked': False}

    ok = (
        bool(meshes)
        and not nonfinite
        and not drivers
        and (args.allow_external or not external_paths)
        and (not orbit['checked'] or not orbit['drifted'])
    )

    report = {
        'file': str(Path(bpy.data.filepath).resolve()),
        'blender_version': bpy.app.version_string,
        'frame': args.frame,
        'visible_meshes': len(meshes),
        'rig_bones': sum(len(o.pose.bones) for o in scene.objects if o.type == 'ARMATURE'),
        'shape_keys': sum(len(k.key_blocks) - 1 for k in bpy.data.shape_keys),
        'nonfinite_objects': nonfinite,
        'invalid_drivers': drivers,
        'external_files': external_paths,
        'builtin_asset_files': builtin_paths,
        'static_orbit': orbit,
        'status': 'PASS' if ok else 'FAIL',
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = args.out.resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + '\n', encoding='utf-8')
    print(text)
    if not ok:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
