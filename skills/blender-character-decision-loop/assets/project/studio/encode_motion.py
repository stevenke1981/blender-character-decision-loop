"""Encode one captured sequence, decode the final MP4, verify it and make a contact sheet."""
import argparse
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageChops, ImageStat

ap = argparse.ArgumentParser()
ap.add_argument('directory', type=Path)
ap.add_argument('source', choices=['clean', 'window', 'hands'])
opt = ap.parse_args()
folder = opt.directory / opt.source
out = opt.directory / {'clean':'motion', 'window':'blender-window', 'hands':'hands'}[opt.source]
paths = [folder / f'{i:04}.png' for i in range(1,193)]
if opt.source == 'window':
    from window_frames import verify
    verify(folder)
elif sorted(folder.glob('*.png')) != paths:
    raise ValueError('Expected exactly frames 0001 through 0192. Inspect missing or extra frames.')
with Image.open(paths[0]) as first:
    size = first.size
for path in paths:
    with Image.open(path) as im:
        if im.size != size:
            raise ValueError('The capture window changed size.')
        im.verify()
mp4 = out.with_suffix('.mp4')
# Use Pillow for PNG input, including on minimal FFmpeg builds without a PNG decoder.
if mp4.exists():
    raise FileExistsError(mp4)
cmd = ['ffmpeg','-v','error','-n','-f','rawvideo','-pix_fmt','rgb24','-s',f'{size[0]}x{size[1]}',
       '-framerate','24','-i','pipe:0','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-an','-c:v','libx264',
       '-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(mp4)]
with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
    for path in paths:
        with Image.open(path) as im:
            proc.stdin.write(im.convert('RGB').tobytes())
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError('FFmpeg failed while encoding ' + str(mp4))
meta = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(mp4)]))
v, = meta['streams']
if (v['codec_name'] != 'h264' or v['avg_frame_rate'] != '24/1' or int(v['nb_frames']) != 192 or
        abs(float(v['duration']) - 8) > .001 or (v['width'],v['height']) != tuple(i+i%2 for i in size)):
    raise ValueError('Unexpected encoded format')
raw = subprocess.check_output(['ffmpeg','-v','error','-xerror','-i',str(mp4),'-vf','scale=400:-2','-pix_fmt','rgb24',
                               '-f','rawvideo','-'])
h, rem = divmod(len(raw), 192*400*3)
if rem or not h:
    raise ValueError('Unexpected decoded byte count')
strip = Image.frombytes('RGB',(400,192*h),raw)
sheet = Image.new('RGB',(1200,h*3))
samples = [1,24,37,49,61,92,115,145,192] if opt.source == 'hands' else [1,42,49,79,97,115,145,164,192]
for i,f in enumerate(samples):
    sheet.paste(strip.crop((0,(f-1)*h,400,f*h)), (400*(i%3), h*(i//3)))
sheet.save(out.with_suffix('.jpg'),quality=95)
# Detect a static screen or a hidden viewport using motion in the centre, excluding menus.
def central(f):
    return strip.crop((90,(f-1)*h+h//4,258,f*h-h//4))
if max(sum(ImageStat.Stat(ImageChops.difference(central(1),central(i))).mean) for i in [43,90,165]) < 3:
    raise ValueError('No substantial movement in the character area.')
print(mp4, v['width'], v['height'], v['nb_frames'], v['duration'])
