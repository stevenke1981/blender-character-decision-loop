"""blender -b head.blend --python-exit-code 1 -P export_glb.py -- head.glb   Export, then re-import to prove the file loads."""
import sys
from pathlib import Path

import bpy

out = str(Path(sys.argv[sys.argv.index('--') + 1]).resolve())
names = sorted(o.name for o in bpy.data.objects if o.type == 'MESH')
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=out)
back = sorted(o.name for o in bpy.data.objects if o.type == 'MESH')
assert back == names, (names, back)
coloured = sum(bool(o.data.color_attributes) for o in bpy.data.objects if o.type == 'MESH')
print('GLB', len(back), 'parts', coloured, 'with colour', sum(len(o.data.polygons) for o in bpy.data.objects if o.type == 'MESH'), 'triangles')
