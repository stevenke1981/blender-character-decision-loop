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
        assert len(list((take / 'hands-preview').glob('*.png'))) == 8
        if '--default-hands' in sys.argv:
            check_default_nails(take / 'hands-preview/0001.png')
            check_default_nails(take / 'hands-preview/0192.png')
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
