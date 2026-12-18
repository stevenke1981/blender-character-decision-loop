"""python closeup.py RENDERS OUT [PART ...]   Enlarge each facial feature in the reference and the model, same box, same scale.

Writes OUT/pairs/<part>__<view>.png (reference left, model right; input for `node judge.js`), and for your own eyes
OUT/<part>.jpg with one row per view: reference | model | model with the reference's contours in green | grey clay in the same
light, if RENDERS/clay exists. A difference that is still there in clay is shape; one that only shows in colour is paint.
OUT/closeup.json has, per crop: shift = how far the model's feature sits from the reference (px, +x right, +y down),
match = correlation after that shift (1 is identical), colour = mean model minus reference RGB.
Boxes follow the landmarks in params.json, so they move with a new character.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from compare import BG, REFS, project, references
from headform import blur, still_column
from place import HERE, VIEW

TALL = 560                                    # enlarged crop height in pixels

def parts(p):
    """part -> (x, row, depth) on his left side, facing azimuth, largest view angle off it, box width and height, paired."""
    if 'parts' in p: return {k: (tuple(q['at']), q['facing'], q['limit'], *q['size'], q['paired']) for k, q in p['parts'].items()}
    e, n, m, k = p['eye'], p['nose'], p['mouth'], p['skull']; depth = lambda v: float(np.interp(v, k['v'], k['F']))
    ear = p['ear']; mid = (ear['v'][0] + ear['v'][-1]) / 2; chin = p['jaw']['v'][0]
    return {'eye': ((e['x'] + 12, e['v'] - 22, e['d'] + e['radius'] - 8), 20, 60, 160, 150, True),
            'nose': ((0, n['alar'][1] - 38, depth(n['alar'][1]) + 25), 0, 75, 190, 210, False),
            'mouth': ((0, m['v'] + 4, depth(m['v'])), 0, 75, 2.6 * m['half'], 150, False),
            'ear': ((ear['base_x'] + ear['flare'] * .7, mid, -13), 80, 95, 170, 220, True),
            'jaw': ((0, chin - 50, depth(chin) - 40), 0, 80, 420, 260, False),
            'neck': ((0, (chin + p['neck_cut']['v'][0]) / 2 - 20, 0), 0, 180, 400, 330, False),
            'hairline': ((0, 290, depth(290) - 40), 0, 40, 440, 240, False)}

def boxes(p, views, only=()):
    """Yield part, tag, view and crop box for every feature that faces the camera."""
    for part, ((x, v, d), facing, limit, w, h, paired) in parts(p).items():
        if only and part not in only: continue
        for side, tag in (((1, '_L'), (-1, '_R')) if paired else ((0, ''),)):
            for view, az in views.items():
                if 'parts' in p and view not in p['parts'][part]['views']: continue
                if abs((az - (side or 1) * facing + 180) % 360 - 180) > limit: continue
                c, r = still_column((az, 512), (side or 1) * x, d), v
                if 'parts' in p: c, r = (float(q) for q in project(np.array([(side or 1) * x, v, d], float), view, az))
                yield part, tag, view, tuple(int(round(q)) for q in (c - w / 2, r - h / 2, c + w / 2, r + h / 2))

def luma(im): return np.asarray(im.convert('L')).astype(float)

def offset(a, b, reach=12):
    """Shift of b against a with the best normalised correlation, ignoring the outer margin."""
    a, b = (blur(blur(q, 1.5), 1.5, 1) for q in (a, b)); r = reach; A = a[r:-r, r:-r]; A = A - A.mean(); best = (-2, 0, 0)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            B = b[r + dy:b.shape[0] - r + dy, r + dx:b.shape[1] - r + dx]; B = B - B.mean()
            best = max(best, (float((A * B).sum() / np.sqrt((A * A).sum() * (B * B).sum() + 1e-9)), dx, dy))
    return best

def contours(im):
    """Mask of the strongest edges, one or two pixels wide, on the enlarged crop."""
    g = blur(blur(luma(im), 4), 4, 1); gy, gx = np.gradient(g); m = np.hypot(gx, gy); s = 2
    ridge = np.where(abs(gx) > abs(gy), (m >= np.roll(m, s, 1)) & (m >= np.roll(m, -s, 1)), (m >= np.roll(m, s, 0)) & (m >= np.roll(m, -s, 0)))
    return ridge & (m > max(np.percentile(m, 82), .6))

def views_of_interest():
    """The stills that show the face, 45 degrees included. The neck is also seen from behind."""
    if VIEW['px'] != 1024: return {k: a for k, (a, _) in REFS.items()}              # a subject with its own parts names the views per part
    return {k: REFS[k][0] for k in ('front', 'left45', 'left', 'right', 'right45', 'back') if k in REFS}

def main(src, dst, only):
    p = json.loads((HERE / 'params.json').read_text(encoding='utf8')); dst = Path(dst); (dst / 'pairs').mkdir(parents=True, exist_ok=True)
    views = {k: a for k, a in views_of_interest().items() if (Path(src) / f'{k}.png').exists()}
    refs = references(list(views)); models = {}; report = {}; rows = {}
    for k in views:
        im = Image.open(Path(src) / f'{k}.png'); models[k] = Image.new('RGB', im.size, BG); models[k].paste(im, (0, 0), im)
    for part, tag, view, box in boxes(p, views, only):
        a, b = refs[view].crop(box), models[view].crop(box); size = (round(TALL * a.width / a.height), TALL)
        match, dx, dy = offset(luma(a), luma(b))
        colour = (np.asarray(b).astype(float) - np.asarray(a)).mean((0, 1)).round().astype(int).tolist()
        report[f'{part}{tag}__{view}'] = {'shift': [dx, dy], 'match': round(match, 3), 'colour': colour}
        A, B = (q.resize(size, Image.LANCZOS) for q in (a, b))
        pair = Image.new('RGB', (2 * size[0] + 20, TALL), 'white'); pair.paste(A, (0, 0)); pair.paste(B, (size[0] + 20, 0)); pair.save(dst / 'pairs' / f'{part}{tag}__{view}.png')
        over = np.asarray(B).copy(); over[contours(A)] = (0, 255, 60)
        cells = [A, B, Image.fromarray(over)]; grey = Path(src) / f'clay/{view}.png'
        if grey.exists(): im = Image.open(grey); flat = Image.new('RGB', im.size, BG); flat.paste(im, (0, 0), im); cells.append(flat.crop(box).resize(size, Image.LANCZOS))
        row = Image.new('RGB', (len(cells) * (size[0] + 20) - 20, TALL + 26), 'white')
        for i, im in enumerate(cells): row.paste(im, (i * (size[0] + 20), 26))
        ImageDraw.Draw(row).text((4, 6), f'{part}{tag} {view}   reference | model | model + reference contours{'   | clay' if len(cells) > 3 else ''}   shift {dx:+d},{dy:+d} px  match {match:.3f}  colour {colour}', fill='black')
        rows.setdefault(part, []).append(row)
    for part, items in rows.items():
        sheet = Image.new('RGB', (items[0].width, sum(r.height for r in items)), 'white'); y = 0
        for r in items: sheet.paste(r, (0, y)); y += r.height
        sheet.save(dst / f'{part}.jpg', quality=88)
    (dst / 'closeup.json').write_text(json.dumps(report, indent=1) + '\n')
    for k, r in report.items(): print(f"{k:18s} shift {r['shift'][0]:+3d},{r['shift'][1]:+3d}  match {r['match']:.3f}  colour {r['colour']}")

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
