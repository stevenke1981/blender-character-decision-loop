"""python frames.py VIDEO OUTDIR INDEX...   Extract exact frames (0-based) as PNG. With no index, print the count.

Pipes raw RGB, so it works with ffmpeg builds that lack a PNG encoder. If ffmpeg is not on PATH, set FFMPEG or write its path to ffmpeg.txt.
"""
import os, re, shutil, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image

LOCAL = Path(__file__).with_name('ffmpeg.txt')          # optional, untracked: the path of ffmpeg on this machine
FFMPEG = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or (LOCAL.exists() and LOCAL.read_text(encoding='utf8').strip())

def decode(video):
    if not FFMPEG: sys.exit('ffmpeg not found: put it on PATH set FFMPEG, or write its path to ffmpeg.txt.')
    info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(video)], capture_output=True, text=True).stderr
    w, h = map(int, re.search(r'Video:.*? (\d{3,5})x(\d{3,5})', info).groups())
    raw = subprocess.run([FFMPEG, '-v', 'error', '-i', str(video), '-an', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)

if __name__ == '__main__':
    video, out, *index = sys.argv[1:]
    clip = decode(video)
    print(clip.shape)
    Path(out).mkdir(parents=True, exist_ok=True)
    if index == ['--orbit']:
        if len(clip) < 9: sys.exit('Too few frames for orbit inspection.')
        index = np.linspace(0, len(clip)-1, 9).round().astype(int)
        sheet = Image.new('RGB', (3*384, 3*216))
        for j, i in enumerate(index):
            thumb = Image.fromarray(clip[i])
            thumb.thumbnail((384, 216))
            sheet.paste(thumb, ((j%3)*384, (j//3)*216))
        sheet.save(Path(out) / 'orbit.jpg', quality=95)
        print('Inspect rotation, identity, and first/last frames:', index.tolist())
    for i in map(int, index):
        Image.fromarray(clip[i]).save(Path(out) / f'f{i:03d}.png')
