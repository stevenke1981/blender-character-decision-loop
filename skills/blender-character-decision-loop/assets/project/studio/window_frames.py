"""Audit the actual timeline field and fixed menu, independently of PNG names."""
import json
import numpy as np
from PIL import Image


def spans(mask):
    return np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)


def glyphs(image, box):
    x, y, w, h = box
    binary = image[y:y+h, x:x+w] > 160
    result = []
    for left, right in spans(binary.any(axis=0)):
        if right-left > h:
            return []
        result.append(np.pad(binary[:, left:right], ((0,0), (0,h-right+left))))
    return result


def calibrate(samples):
    # Isolate changing fields, then require nine distinct single digits and "10".
    changed = np.ptp(samples, axis=0) > 40
    for y, end in reversed(spans(changed.any(axis=1))):
        h = end-y
        if not 7 <= h <= 40:
            continue
        columns = np.flatnonzero(changed[y:end].any(axis=0))
        for group in np.split(columns, np.where(np.diff(columns) > h//2)[0]+1):
            w = group[-1]-group[0]+1
            if not 1.05*h <= w <= 2.6*h:
                continue
            box = tuple(map(int, (max(0,group[0]-h), max(0,y-2), w+2*h, h+4)))
            rows = [glyphs(im, box) for im in samples]
            if list(map(len,rows)) != [1]*9+[2]:
                continue
            templates = np.stack([rows[-1][1]] + [r[0] for r in rows[:-1]])
            if len(np.unique(templates,axis=0)) == 10:
                return box, templates
    raise ValueError('Cannot identify the timeline. Show frames 1–10 and a dark theme in the dedicated window.')


def verify(folder):
    def read(f):
        with Image.open(folder/f'{f:04}.png') as im:
            return np.asarray(im.convert('L'))
    data = dict(status='FAIL', tested=0, errors=[])
    try:
        if sorted(folder.glob('*.png')) != [folder/f'{i:04}.png' for i in range(1,193)]:
            raise ValueError('Expected exactly frames 0001 through 0192. Inspect missing or extra frames.')
        samples = [read(i) for i in range(1,11)]
        box, templates = calibrate(samples)
        data['field'] = box
        height, width = samples[0].shape
        def menu(im):
            return im[:max(1,height//23), :width//4]
        baseline = menu(samples[0])
        if np.ptp(baseline) < 60:
            raise ValueError('Missing fixed menu detail')
        for f in range(1,193):
            im = samples[f-1] if f <= 10 else read(f)
            value = ''
            for g in glyphs(im, box):
                distances = (templates != g).sum(axis=(1,2))
                idx = int(distances.argmin())
                value += str(idx) if distances[idx] <= max(2, templates[idx].sum()*.35) else '?'
            shifted = not np.array_equal(menu(im),baseline)
            if shifted or value != str(f) or im.shape != samples[0].shape:
                data['errors'].append(dict(frame=f, displayed=value, menu_changed=shifted))
            data['tested'] += 1
        if data['errors']:
            raise ValueError(f"Window verification failed at {data['errors'][0]}")
        data['status'] = 'PASS'
    except Exception as exc:
        data['reason'] = str(exc)
        raise
    finally:
        (folder.parent/'window-frames.json').write_text(json.dumps(data,indent=2), encoding='utf8')
    return data
