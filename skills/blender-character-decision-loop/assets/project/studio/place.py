"""Where the current subject lives and how its pictures are scaled. The head is this folder; SUBJECT=body is ./body/.

view.json: px canvas size, metres_per_px, top and floor (rows of the highest and lowest point), crop of
the comparison pairs, orbit angles of the video frames that are compared besides the reference
views, detail_only references whose pose differs from the rest (close-ups only).
"""
import json
import os
from pathlib import Path

CODE = Path(__file__).resolve().parent; HERE = CODE / os.environ.get('SUBJECT', '')
VIEW = {'px': 1024, 'metres_per_px': .00037, 'top': 106, 'floor': 919, 'crop': [172, 86, 852, 940], 'orbit': [30, 60, 90, 120, 150, 210, 240, 270, 300, 330], 'detail_only': []}
if (HERE / 'view.json').exists(): VIEW |= json.loads((HERE / 'view.json').read_text())
PX, S, TOP, FLOOR, CROP = VIEW['px'], VIEW['metres_per_px'], VIEW['top'], float(VIEW['floor']), tuple(VIEW['crop'])
MID = PX // 2
