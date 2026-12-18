"""Offline Blender integration test using an existing template body. Requires Blender, Pillow, ffmpeg and ffprobe."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

studio = Path(__file__).resolve().parents[1] / 'skills/blender-character-decision-loop/assets/project/studio'
source = Path(sys.argv[1]).resolve(strict=True)


def blender(model, tool, *args, rejected=None):
    cmd = ['blender', '-b', model, '--disable-autoexec', '--python-exit-code', '1', '-P', studio/tool, '--', *args]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if rejected is not None:
        assert p.returncode and rejected in p.stdout, p.stdout[-1000:]
    elif p.returncode:
        raise RuntimeError(p.stdout[-1000:])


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
    assert data['status'] == 'PASS' and data['frames'] == 192 and data['bones'] == 20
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
