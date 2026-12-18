"""Offline Blender integration test using an existing template body. Requires Blender, Pillow, ffmpeg and ffprobe."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

studio = Path(__file__).resolve().parents[1] / 'skills/blender-character-decision-loop/assets/project/studio'
source = Path(sys.argv[1]).resolve(strict=True)
# Pass an initialized studio directory to exercise the optional local hand module.
if len(sys.argv) > 2:
    studio = Path(sys.argv[2]).resolve(strict=True)


def blender(model, tool, *args, rejected=None):
    cmd = ['blender', '-b', model, '--disable-autoexec', '--python-exit-code', '1', '-P', studio/tool, '--', *args]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if rejected is not None:
        assert p.returncode and rejected in p.stdout, p.stdout[-1000:]
    elif p.returncode:
        raise RuntimeError(p.stdout[-1000:])


def check_default_nails(png):
    # Regression for the default 1280x720 dorsal view only. Sample rose beds
    # on four fingers and the inward-facing thumb, then their mirrored regions.
    from PIL import Image
    with Image.open(png) as im:
        im = im.convert('RGB')
        assert im.size == (1280, 720)
        for x, y in [(260,173), (322,110), (390,82), (450,120), (550,350)]:
            for cx in (x, im.width-x):
                crop = im.crop((cx-17,y-17,cx+17,y+17))
                assert sum(r-g > 25 and abs(g-b) < 8 for r,g,b in (crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata())) > 100, (cx, y)


def check_default_web_and_wrist(png):
    """Fixed camera and default colours only. Detect a V notch or a narrow dark wrist band."""
    from PIL import Image, ImageStat
    with Image.open(png) as source:
        green = source.convert('RGB').getchannel('G')
        for x0 in (452, 782):
            contour = [next((y for y in range(366,440) if green.getpixel((x,y)) < 215), 440)
                       for x in range(x0,x0+46)]
            deepest = max(contour)
            assert 398 <= deepest <= 414 and sum(y >= deepest-3 for y in contour) >= 12, (png, x0)
        for x in (352,928):
            rows = [ImageStat.Stat(green.crop((x-54,y,x+54,y+1))).mean[0] for y in range(621,659)]
            assert max(abs(a-b) for a,b in zip(rows, rows[1:])) < 1.2, (png,x)


def check_default_palm(png):
    """At the oblique return, reject the old vertical trench and cylindrical forearm."""
    from PIL import Image, ImageStat
    with Image.open(png) as source:
        green = source.convert('RGB').getchannel('G')
        for x in (352,928):
            for y in (410,430,450):
                strip = [ImageStat.Stat(green.crop((i-2,y-10,i+2,y+10))).mean[0]
                         for i in range(x-40,x+41,4)]
                assert max(strip)-min(strip) < 68, (png,x,y)
            def width(y):
                return sum(green.getpixel((i,y)) < 208 for i in range(x-100,x+100))
            assert width(690) > 1.08*width(570), (png,x)


with tempfile.TemporaryDirectory() as td:
    take = Path(td) / 'take'
    rig = take / 'rigged.blend'
    original = hashlib.sha256(source.read_bytes()).digest()
    blender(source, 'rig_motion.py', '--out', take)
    blender(source, 'rig_motion.py', '--out', take, rejected='new output directory')
    assert hashlib.sha256(source.read_bytes()).digest() == original
    blender(rig, 'check_wardrobe.py')
    blender(rig, 'check_motion.py')
    report = take / 'motion-check.json'
    data = json.loads(report.read_text())
    assert data['status'] == 'PASS' and data['frames'] == 192 and data['bones'] == (58 if data['hands'] else 20)
    assert set(data['wrists']) == {'.L','.R'}
    for w in data['wrists'].values():
        assert w['wrist_step_deg'] < 3 and w['roll_deg'] < 8 and w['forearm_step_deg'] < 15
    assert 2 < data['wrists']['.R']['bend_deg'] < 12
    if '--default-hands' in sys.argv:
        assert data['bones'] == 58
        assert all(h['visible_nail_materials'] for h in data['hands'].values())
    if data['hands']:
        assert set(data['hands']) == {'.L', '.R'}
        for hand in data['hands'].values():
            assert not hand['intersection_frames'] and not hand['uv_overlaps']
            assert hand['max_wrist_gap_mm'] < .1 and len(hand['peak_travel_mm']) == 5
            assert list(hand['nail_faces'].values()) == [[6,2]]*5
        blender(rig, 'record_motion.py', '--hands', '--preview')
        assert len(list((take / 'hands-preview').glob('*.png'))) == 12
        if '--default-hands' in sys.argv:
            check_default_nails(take / 'hands-preview/0001.png')
            check_default_nails(take / 'hands-preview/0192.png')
            assert all(h['shared_wrist'] for h in data['hands'].values())
            assert all(h['palm_texture'] == [2048,2048] for h in data['hands'].values())
            check_default_palm(take / 'hands-preview/0151.png')
            for frame in (1,35,192):
                check_default_web_and_wrist(take / f'hands-preview/{frame:04d}.png')
    else:
        blender(rig, 'record_motion.py', '--hands', rejected='verified articulated pair')
    report.write_text(json.dumps(dict(data, sha256='wrong')), encoding='utf8')
    blender(rig, 'record_motion.py', rejected='Run check_motion.py')
    report.write_text(json.dumps(data), encoding='utf8')
    blender(rig, 'record_motion.py')
    cmd = [sys.executable, studio / 'encode_motion.py', take, 'clean']
    subprocess.run(cmd, check=True)
    assert (take/'motion.jpg').stat().st_size > 0
    (take/'clean/0003.png').unlink()
    p = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
    assert p.returncode and 'exactly frames' in p.stderr
    print('PASS rig, wardrobe, contact, stale checks, MP4 and missing frame')
