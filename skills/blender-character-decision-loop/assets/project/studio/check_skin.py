"""Export a static skinned GLB and diagnose round trips in a disposable Blender process."""
import argparse
import json
import struct
import sys
from pathlib import Path
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from motion_rig import unique_rig


def inspect_glb(path):
    with path.open('rb') as stream:
        magic, version, size, length, kind = struct.unpack('<4sIII4s', stream.read(20))
        if (magic, version, size, kind) != (b'glTF', 2, path.stat().st_size, b'JSON'):
            raise ValueError('Invalid GLB header')
        doc = json.loads(stream.read(length))
    parts = []
    for node in doc['nodes']:
        if 'mesh' not in node:
            continue
        name = node.get('name','?')
        if 'skin' not in node:
            raise ValueError('GLB node lacks skin: '+name)
        joints = doc['skins'][node['skin']]['joints']
        if not joints or any(not 0 <= j < len(doc['nodes']) for j in joints):
            raise ValueError('Invalid skin joints: '+name)
        for p in doc['meshes'][node['mesh']]['primitives']:
            attr = p['attributes']
            for field in ('WEIGHTS_0','JOINTS_0'):
                if field not in attr:
                    raise ValueError('Missing '+field+' on '+name)
                slot = doc['accessors'][attr[field]]
                if slot['type'] != 'VEC4' or slot['count'] != doc['accessors'][attr['POSITION']]['count']:
                    raise ValueError('Invalid skin accessor: '+name)
        parts.append(name)
    return sorted(parts)


def snapshot():
    scene = bpy.context.scene
    rig = unique_rig(scene)
    rig.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    parts, issues, textures, weights, bounds = [], [], {}, {}, []
    for ob in scene.objects:
        if ob.type != 'MESH':
            continue
        parts.append(ob.name)
        mods = [m for m in ob.modifiers if m.type=='ARMATURE']
        groups = {g.index:g.name for g in ob.vertex_groups if g.name in rig.data.bones}
        if len(mods)!=1 or mods[0].object!=rig or not groups:
            issues.append(ob.name)
        else:
            used = set()
            for v in ob.data.vertices:
                active = [g for g in v.groups if g.group in groups and g.weight > 0]
                if not abs(sum(g.weight for g in active)-1.) < .003:
                    issues.append(ob.name)
                    break
                used.update(groups[g.group] for g in active)
            weights[ob.name] = sorted(used)
        for mat in ob.data.materials:
            if mat and mat.node_tree:
                for n in mat.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image and any(o.is_linked for o in n.outputs):
                        textures.setdefault(ob.name, set()).add(tuple(n.image.size))
        bounds.extend(tuple(ob.matrix_world @ v.co) for v in ob.data.vertices)
    return dict(parts=sorted(parts), bones=sorted(rig.data.bones.keys()), size=np.ptp(bounds,axis=0).tolist(),
                issues=issues, weights=weights, textures={k:sorted(v) for k,v in textures.items()})


def load(path, **kwargs):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if 'FINISHED' not in bpy.ops.import_scene.gltf(filepath=str(path), **kwargs):
        raise ValueError('Import failed')
    return snapshot()


def run(report, path, export):
    sc = bpy.context.scene
    sc.frame_set(1)
    for ob in list(sc.objects):
        if ob.get('stage') or ob.name.startswith('Ink | '):
            bpy.data.objects.remove(ob,do_unlink=True)
    first = report['expected'] = snapshot()
    if first['issues'] or any(0 in size for sizes in first['textures'].values() for size in sizes):
        raise ValueError('Unbound source mesh or missing texture')
    if export:
        if path.exists():
            raise FileExistsError(path)
        if 'FINISHED' not in bpy.ops.export_scene.gltf(filepath=str(path), export_format='GLB',
                export_cameras=False, export_lights=False, export_animations=False,
                export_apply=False, export_skins=True, export_all_influences=True):
            raise ValueError('Export failed')
    report['nodes'] = inspect_glb(path)
    if report['nodes'] != first['parts']:
        raise ValueError('GLB mesh inventory differs from source')
    back = report['default'] = load(path)
    suspect = (set(back['parts'])-set(first['parts'])) | set(back['issues'])
    report['suspects'] = [dict(name=o.name, parent=o.parent.name if o.parent else None,
        bone=o.parent_bone, modifiers=[m.type for m in o.modifiers])
        for o in bpy.context.scene.objects if o.name in suspect]
    if suspect:
        if 'disable_bone_shape' not in bpy.ops.import_scene.gltf.get_rna_type().properties:
            raise ValueError('Cannot isolate importer bone shapes in this Blender version')
        back = report['without_shapes'] = load(path,disable_bone_shape=True)
    mismatch = [k for k in ('parts','bones','weights','textures','issues') if first[k]!=back[k]]
    if not np.allclose(first['size'],back['size'],atol=.00015,rtol=0):
        mismatch.append('dimensions')
    if mismatch:
        raise ValueError('Round-trip mismatch: '+', '.join(mismatch))
    report.update(status='PASS', importer_helpers=sorted(suspect))


if __name__ == '__main__':
    if not bpy.app.background or not bpy.data.filepath:
        raise RuntimeError('Use only a dedicated background session with a saved rig.')
    parser = argparse.ArgumentParser()
    parser.add_argument('--glb',type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    root = Path(bpy.data.filepath).parent
    report = dict(status='FAIL')
    try:
        run(report, args.glb.resolve() if args.glb else root/'skin.glb', not args.glb)
    except Exception as exc:
        report['reason'] = str(exc)
        raise
    finally:
        (root/'skin-check.json').write_text(json.dumps(report,indent=2),encoding='utf8')
