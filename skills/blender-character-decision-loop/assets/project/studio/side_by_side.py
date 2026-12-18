"""python side_by_side.py TURNTABLE_DIR OUT.mp4   Reference orbit on the left, model turntable on the right, matched by yaw."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from compare import BG, CROP, references
from frames import FFMPEG
from place import HERE

folder, out = sys.argv[1:3]
yaw = np.array(json.loads((HERE / 'data/yaw.json').read_text())['yaw'])
shots = sorted(Path(folder).glob('t*.png')); pick = [int(np.argmin(abs(yaw - float(p.stem[1:])))) for p in shots]
refs = references(sorted({f'f{i:03d}' for i in pick})); w, h = CROP[2] - CROP[0], CROP[3] - CROP[1]; shrink = min(1, 1000 / h)
size = (round(w * shrink) * 2, round(h * shrink / 2) * 2)
codecs = subprocess.run([FFMPEG, '-hide_banner', '-encoders'], capture_output=True, text=True).stdout
codec = next(c for c in ('libx264', 'h264_nvenc', 'h264_mf', 'mpeg4') if f' {c} ' in codecs)
pipe = subprocess.Popen([FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % size, '-r', '12', '-i', '-',
                         '-c:v', codec, '-b:v', '6M', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
for p, i in zip(shots, pick):
    im = Image.open(p); frame = Image.new('RGB', (2 * w, h), BG); model = im.crop(CROP)
    frame.paste(refs[f'f{i:03d}'].crop(CROP), (0, 0)); frame.paste(model, (w, 0), model); pipe.stdin.write(frame.resize(size).tobytes())
pipe.stdin.close()
sys.exit(pipe.wait() or print(out, len(shots), 'frames', codec))
