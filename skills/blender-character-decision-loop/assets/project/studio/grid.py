"""python grid.py IMAGE X0,Y0,X1,Y1 OUT.png   Enlarge a crop with a 20 px ruler, to read off landmark coordinates."""
import sys
from PIL import Image, ImageDraw

src, box, out = sys.argv[1:4]; box = tuple(map(int, box.split(','))); k = 1200 / (box[2] - box[0])
im = Image.open(src).convert('RGB').crop(box).resize((1200, round(k * (box[3] - box[1]))), Image.BICUBIC); d = ImageDraw.Draw(im)
for axis, (a, b) in enumerate(((box[0], box[2]), (box[1], box[3]))):
    for v in range(-(-a // 20) * 20, b, 20):
        p = (v - a) * k; line = [p, 0, p, im.height] if axis == 0 else [0, p, im.width, p]
        d.line(line, fill=(255, 0, 0) if v % 100 == 0 else (0, 200, 255))
        if v % 40 == 0: d.text((p + 2, 2) if axis == 0 else (2, p + 1), str(v), fill=(255, 255, 0))
im.save(out); print(out, im.size)
