"""python controls.py PAIRS OUT   (PAIRS from compare.py or closeup.py) Known-answer pairs that show whether the judge can tell good from bad.

same/    reference against itself            -> should score near 4
stretch/ reference against itself, 15% wider -> should drop, mostly on outline
wrong/   reference against another angle     -> should score low
Then: node judge.js OUT/same same.json, and the same for stretch and wrong.
"""
import sys
from pathlib import Path
from PIL import Image

src, dst = map(Path, sys.argv[1:3]); W = (Image.open(next(src.glob('left*.png'), None) or next(src.glob('*__*.png'))).width - 20) // 2
half = lambda n: Image.open(src / f'{n}.png').crop((0, 0, W, Image.open(src / f'{n}.png').height))
def save(kind, name, right):
    ref = half(name); pair = Image.new('RGB', (2 * W + 20, ref.height), 'white')
    pair.paste(ref, (0, 0)); pair.paste(right, (W + 20, 0)); (dst / kind).mkdir(parents=True, exist_ok=True); pair.save(dst / kind / f'{name}.png')
enlarged = sorted(p.stem for p in src.glob('*__*.png'))             # close-ups from closeup.py: only same/ and wrong/
for name in enlarged:
    part, view = name.split('__'); other = {'front': 'left', 'left': 'front'}.get(view)
    if other is None or f'{part}__{other}' not in enlarged: continue
    for kind, pick in (('same', name), ('wrong', f'{part}__{other}')):
        pair = Image.open(src / f'{name}.png').copy(); w = (pair.width - 20) // 2; pair.paste(Image.open(src / f'{pick}.png').crop((0, 0, w, pair.height)), (w + 20, 0))
        (dst / kind).mkdir(parents=True, exist_ok=True); pair.save(dst / kind / f'{name}.png')
if enlarged: sys.exit()
front = next(n for n in ('front', 'front0') if (src / f'{n}.png').exists())
for name, other in ((front, 'left45'), ('left', 'left45'), ('right45', front)):
    ref = half(name); wide = ref.resize((int(W * 1.15), ref.height), Image.LANCZOS); x = (wide.width - W) // 2
    save('same', name, ref); save('stretch', name, wide.crop((x, 0, x + W, ref.height))); save('wrong', name, half(other))
