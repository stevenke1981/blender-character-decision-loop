"""Capture a verified motion test. Background = clean Workbench frames. Dedicated UI = Blender window screenshots."""
import argparse
import json
import hashlib
import math
import sys
import traceback
from pathlib import Path
import bpy
from mathutils import Vector

ap = argparse.ArgumentParser()
ap.add_argument('--window', action='store_true', help='Dedicated disposable Blender process only. Quits after capture.')
ap.add_argument('--hands', action='store_true', help='Both skinned hands, wrist-local inspection camera')
ap.add_argument('--redraw', action='store_true', help='Force a synchronous swap in the retry window')
ap.add_argument('--retry', action='store_true', help='Use a separate directory for a second capture')
ap.add_argument('--hem-preview', action='store_true')
ap.add_argument('--preview', action='store_true')
ap.add_argument('--azimuth', type=float, default=12)
args = ap.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
src = Path(bpy.data.filepath)
root = src.parent
check = root/'motion-check.json'
report = json.loads(check.read_text(encoding='utf8')) if check.is_file() else {}
with src.open('rb') as stream:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(chunk)
if (report.get('status') != 'PASS' or report.get('file') != src.name or
        report.get('sha256') != digest.hexdigest()):
    raise ValueError('Run check_motion.py on the saved rig before recording.')
if bpy.app.background == args.window:
    raise ValueError('Use --window only for a new, dedicated Blender UI session.')
if args.hands and (args.window or len(report.get('hands', {})) != 2):
    raise ValueError('Use --hands in background mode with a verified articulated pair.')
folder = root / ('window' if args.window else 'hands' if args.hands else 'clean')
if args.hem_preview:
    if args.window or args.hands or args.preview:
        raise ValueError('Use --hem-preview alone')
    folder = root/'hem-preview'
if args.retry:
    if not args.window:
        raise ValueError('Retry applies to the window only')
    folder = root/'retry'/'window'
if args.preview:
    folder = folder.with_name(folder.name + '-preview')
folder.mkdir(parents=True, exist_ok=False)
scene = bpy.context.scene
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.render.image_settings.compression = 15
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = 'Standard'
scene.render.film_transparent = False
sys.path.insert(0, str(Path(__file__).resolve().parent))
import motion_rig
rig = motion_rig.unique_rig(scene)
H = motion_rig.roles(rig)['head'].tail_local.z
center = Vector((0, 0, H*.52))
a = math.radians(args.azimuth)
offset = Vector((math.sin(a), -math.cos(a), .135))
rot = (-offset).to_track_quat('-Z','Y')
frames = [1,42,79,88,94,113,163,192] if args.preview else range(1,193)


def shade(s):
    s.type = 'SOLID'
    s.light = 'STUDIO'
    s.color_type = 'VERTEX' if scene.objects.get('BaseBody') and scene.objects['BaseBody'].data.color_attributes else 'MATERIAL'
    s.show_cavity = True
    s.cavity_type = 'WORLD'
    s.curvature_ridge_factor = 1.1
    s.show_specular_highlight = True


def inspect_hands(cam):
    # Preserve handedness. Only rotate the evaluated 3D geometry into the two inspection views.
    from mathutils import Matrix
    scene.display.shading.color_type = 'TEXTURE'
    scene.display.shading.cavity_type = 'BOTH'
    scene.display.shading.curvature_ridge_factor = 1.3
    for obj in list(scene.objects):
        obj.hide_render = True
    cam.hide_render = False
    cam.rotation_euler = (0, 0, 0)
    pairs = []
    for i, side in enumerate(('.L', '.R')):
        hand = scene.objects['Hand'+side]
        frame = Matrix(json.loads(hand['hand_setup'])['basis'])
        size = frame.col[1].length
        up, back = frame.col[1].normalized(), frame.col[2].normalized()
        basis = Matrix((up.cross(back), up, back)).to_4x4()
        sources = (hand,) if report['hands'][side].get('shared_wrist') else (hand, scene.objects['Arm'+side])
        for source in sources:
            copy = bpy.data.objects.new('Study '+source.name, source.data.copy())
            scene.collection.objects.link(copy)
            if source != hand:
                copy.data.materials[0] = hand.data.materials[0]
            pairs.append((source, copy, side, basis, i))
    cam.location = (0, size * 66, 2.)
    cam.data.ortho_scale = size * 477
    views = (1, 22, 35, 42, 51, 84, 86, 116, 121, 130, 151, 192) if args.preview else range(1, 193)
    for f in views:
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        phase = min(1., max(0., min(f-58, 192-f)/54))
        angle = math.radians(12 + 168 * phase**2 * (3-2*phase))
        for source, copy, side, basis, i in pairs:
            pb = motion_rig.roles(rig,True)['hand'+side]
            matrix = rig.matrix_world @ pb.matrix @ pb.bone.matrix_local.inverted()
            view = Matrix.Translation(((i-.5)*215*size, 0, 0))
            view @= Matrix.Rotation(angle * (2*i-1), 4, 'Y')
            obj = source.evaluated_get(deps)
            copy.matrix_world = (view @ basis @ Matrix.Translation(-pb.bone.head_local)
                                 @ matrix.inverted() @ obj.matrix_world)
            if len(obj.data.vertices) != len(copy.data.vertices):
                old = copy.data
                copy.data = bpy.data.meshes.new_from_object(obj, depsgraph=deps)
                bpy.data.meshes.remove(old)
            coords = [0.] * (len(obj.data.vertices)*3)
            obj.data.vertices.foreach_get('co', coords)
            copy.data.vertices.foreach_set('co', coords)
            copy.data.update()
        scene.render.filepath = str(folder / f'{f:04}.png')
        bpy.ops.render.render(write_still=True)


def render():
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.display.render_aa = '8'
    shade(scene.display.shading)
    scene.world = bpy.data.worlds.new('Motion preview')
    scene.world.color = (.76,.84,.88)
    scene.display.shading.background_type = 'WORLD'
    cam = bpy.data.objects.new('Motion camera', bpy.data.cameras.new('Motion camera'))
    scene.collection.objects.link(cam)
    cam.location = center + offset * H * 4
    cam.rotation_euler = rot.to_euler()
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = H*2.28
    scene.camera = cam
    if args.hands:
        return inspect_hands(cam)
    for o in scene.objects:
        if o.name.startswith('Ink | ') or o.get('stage'):
            o.hide_render = True
    if args.hem_preview:
        hem = json.loads((root/'binding.json').read_text(encoding='utf8'))['hem']
        keys = [scene.objects[n].data.shape_keys.key_blocks[k] for n,k in hem.get('keys',{}).items()]
        cam.data.ortho_scale = H*.76
        target = Vector((0,-H*.035,H*.46))
        for name, direction in [('front',Vector((0,-1,0))), ('side',Vector((1,0,0)))]:
            cam.location = target + direction * H * 3
            cam.rotation_euler = (-direction).to_track_quat('-Z','Y').to_euler()
            for phase in (['before','after'] if keys else ['current']):
                for key in keys:
                    key.mute = phase == 'before'
                for f in (148,149,162,163,174,175):
                    scene.frame_set(f)
                    scene.render.filepath = str(folder / f'{name}-{f:04}-{phase}.png')
                    bpy.ops.render.render(write_still=True)
        return
    for r, z, c in [(.49,-.026,(.092,.168,.215)), (.484,-.017,(.29,.58,.60)), (.48,-.004,(.55,.69,.73))]:
        bpy.ops.mesh.primitive_cylinder_add(vertices=128,radius=H*r,depth=.008*H,location=(0,0,H*z))
        ob=bpy.context.object
        m=bpy.data.materials.new('Plinth')
        m.diffuse_color=(*c,1)
        ob.data.materials.append(m)
    for f in frames:
        scene.frame_set(f)
        scene.render.filepath = str(folder / f'{f:04}.png')
        bpy.ops.render.render(write_still=True)


def window_capture():
    # Only the current Blender window is captured. No desktop or microphone access.
    win = bpy.context.window_manager.windows[0]
    screen = win.screen
    area = max((v for v in screen.areas if v.type == 'VIEW_3D'), key=lambda v:v.width*v.height)
    space = area.spaces.active
    space.region_3d.view_perspective = 'ORTHO'
    space.region_3d.view_rotation = rot
    space.region_3d.view_location = center
    space.region_3d.view_distance = H * 1.02 * max(1.2, area.width/area.height)
    for ob in scene.objects:
        if ob.get('stage'):
            ob.hide_set(True)
    shade(space.shading)
    space.overlay.show_overlays = True
    space.overlay.show_relationship_lines = False
    space.overlay.show_floor = True
    space.overlay.show_extras = False
    space.overlay.show_bones = True
    rig.show_in_front = True
    rig.data.display_type = 'STICK'
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    it = iter(frames)
    scene.frame_set(next(it))
    def pause():
        (folder.parent/'window-paused.txt').write_text(
            'Session changed. Capture stopped and window left open.', encoding='utf8')
        print('Capture paused. Session changed. Preserving window.', flush=True)

    def tick():
        try:
            if bpy.data.is_dirty or win.screen != screen or win.scene != scene or Path(bpy.data.filepath) != src:
                pause()
                return None
            with bpy.context.temp_override(window=win, screen=screen, area=area):
                if args.redraw:
                    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
                result = bpy.ops.screen.screenshot(filepath=str(folder/f'{scene.frame_current:04}.png'))
                if 'FINISHED' not in result:
                    raise RuntimeError('Screenshot failed')
            f = next(it, None)
            if f is None:
                bpy.ops.wm.quit_blender()
                return None
            scene.frame_set(f)
            for v in screen.areas:
                v.tag_redraw()
            return .18 if args.redraw else .075
        except Exception:
            traceback.print_exc()
            if bpy.data.is_dirty or win.screen != screen or win.scene != scene or Path(bpy.data.filepath) != src:
                pause()
            else:
                bpy.ops.wm.quit_blender()
            return None
    bpy.app.timers.register(tick, first_interval=.8)


if args.window:
    window_capture()
else:
    render()
