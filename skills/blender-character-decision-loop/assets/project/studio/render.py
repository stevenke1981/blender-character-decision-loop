"""blender -b head.blend --python-exit-code 1 -P render.py -- OUTDIR [--clay] [--basis] NAME=AZIMUTH[,ELEVATION[,DISTANCE]] ...

Orthographic renders registered to the references: the canvas of view.json, turntable axis in the middle column, same pixel scale.
With a distance (in reference pixels) the camera has perspective and frames the middle of the figure, as measure_body.py solved it.
The shadow under the chin comes from the lights in lights.json, not from paint, so the model is always judged lit.
--clay   same light, one grey material: a difference that stays is shape, one that goes away is colour.
--basis  each light of lights.json alone at energy 1, as linear half-size arrays, for fit_light.py.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from place import CODE, CROP, FLOOR, HERE, MID, PX, S, TOP

out, *shots = sys.argv[sys.argv.index('--') + 1:]
clay, basis = ('--clay' in shots), ('--basis' in shots); shots = [s for s in shots if s[:2] != '--']
lights = 'lights_all.json' if basis else 'lights.json'; rig = json.loads((HERE / lights if (HERE / lights).exists() else CODE / lights).read_text())      # a body uses the head's light
far = PX * S / .379     # light distances were set for the head

def use_gpu():
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA', 'HIP', 'ONEAPI', 'METAL'):
        try: prefs.compute_device_type = kind
        except TypeError: continue
        prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices: d.use = d.type == kind
            return 'GPU'
    return 'CPU'

sc = bpy.context.scene
sc.render.engine = 'CYCLES'; sc.cycles.device = use_gpu(); sc.cycles.samples = 24 if basis else 64 if PX <= 1024 else 28; sc.cycles.use_denoising = True
sc.render.use_persistent_data = True; sc.cycles.seed = 1
sc.render.resolution_x = sc.render.resolution_y = 512 if basis else PX; sc.render.film_transparent = True
sc.render.use_border = True; pad = PX // 32              # only the part that is compared
sc.render.border_min_x, sc.render.border_max_x = max(CROP[0] - pad, 0) / PX, min(CROP[2] + pad, PX) / PX
sc.render.border_min_y, sc.render.border_max_y = 1 - min(CROP[3] + pad, PX) / PX, 1 - max(CROP[1] - pad, 0) / PX
sc.view_settings.view_transform = 'Standard'
sc.render.image_settings.file_format = 'OPEN_EXR' if basis else 'PNG'; sc.render.image_settings.color_mode = 'RGBA'
if basis: sc.render.image_settings.color_depth = '32'
w = bpy.data.worlds.new('Soft'); sc.world = w; w.use_nodes = True
bg = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND')
bg.inputs[0].default_value = (*rig['world']['color'], 1); bg.inputs[1].default_value = rig['world']['energy']
cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam'))
cam.data.type = 'ORTHO'; cam.data.ortho_scale = PX * S; cam.data.clip_start = .01; cam.data.clip_end = 100
sc.collection.objects.link(cam); sc.camera = cam
# Lights ride with the camera, as in the video. Positions: x right, y up, z towards the camera, head at z = -1.
lamps = {}
for l in rig['lights']:
    lamp = lamps[l['name']] = bpy.data.objects.new(l['name'], bpy.data.lights.new(l['name'], 'AREA'))
    lamp.data.energy = l['energy'] * far ** 2; lamp.data.size = l['size'] * far; lamp.data.color = l['color']
    sc.collection.objects.link(lamp); lamp.parent = cam; lamp.location = Vector(l['loc']) * far
    lamp.rotation_euler = (Vector((0, 0, -1)) - Vector(l['loc'])).to_track_quat('-Z', 'Y').to_euler()
    lamp.visible_camera = False
if clay:
    grey = bpy.data.materials.new('Clay'); grey.use_nodes = True
    b = next(n for n in grey.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = (.5, .5, .5, 1); b.inputs['Roughness'].default_value = .6
    bpy.context.view_layer.material_override = grey
Path(out).mkdir(parents=True, exist_ok=True)
pivot = Vector((0, 0, (FLOOR - MID) * S))
for shot in shots:
    name, angle = shot.split('=')
    angle, *more = (float(q) for q in angle.split(',')); a = math.radians(angle); e = math.radians(more[0] if more else 0); wide = len(more) > 1
    away = more[1] * S if wide else far; target = Vector((0, 0, (FLOOR - (TOP + FLOOR) / 2) * S)) if wide else pivot
    cam.data.type = 'PERSP' if wide else 'ORTHO'; cam.data.shift_y = ((TOP + FLOOR) / 2 - MID) / PX if wide else 0; cam.data.angle = 2 * math.atan(PX * S / 2 / away)
    for l in rig['lights']: lamps[l['name']].location = Vector(l['loc']) * far + Vector((0, 0, far - away))            # the light stays near the figure
    cam.location = target + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * away
    cam.rotation_euler = (math.pi / 2 - e, 0, a)
    path = str(Path(out).resolve() / name)
    if not basis:
        sc.render.filepath = path; bpy.ops.render.render(write_still=True); continue
    layers = []
    for pick in ('world', *lamps):
        bg.inputs[1].default_value = float(pick == 'world')
        for k, lamp in lamps.items(): lamp.hide_render = k != pick
        sc.render.filepath = path + '.exr'; bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(path + '.exr'); px = np.empty(512 * 512 * 4, np.float32); im.pixels.foreach_get(px); bpy.data.images.remove(im)
        layers.append(px.reshape(512, 512, 4)[::-1].astype(np.float16))
    Path(path + '.exr').unlink(); np.save(path + '.npy', np.stack(layers))
