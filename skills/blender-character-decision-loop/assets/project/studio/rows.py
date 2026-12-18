"""python rows.py RENDER_DIR VIEW V0 V1 [STEP]   Silhouette edges per row, reference against model, in pixels from the axis.

Columns: row, reference left/right, model left/right, model minus reference. Positive means the model is too wide there.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from compare import references
from measure import extents, mask_of

folder, view, v0, v1, *step = sys.argv[1:]
ref = np.stack(extents(mask_of(np.asarray(references([view])[view]))))
model = np.stack(extents(np.asarray(Image.open(Path(folder) / f'{view}.png'))[..., 3] > 127))
print('  row   ref L   ref R | model L model R |  dL   dR')
for v in range(int(v0), int(v1), int(step[0]) if step else 10):
    a, b, c, d = 512 - ref[0, v], ref[1, v] - 512, 512 - model[0, v], model[1, v] - 512
    print(f'{v:5d} {a:7.0f} {b:7.0f} | {c:7.0f} {d:7.0f} | {c - a:+4.0f} {d - b:+4.0f}')
