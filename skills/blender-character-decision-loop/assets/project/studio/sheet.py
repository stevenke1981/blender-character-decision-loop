"""python sheet.py OUT COLUMNS CELL IMAGE...   Labelled contact sheet."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw
out, cols, cell, *files = sys.argv[1:]
cols, cell = int(cols), int(cell)
rows = -(-len(files) // cols)
sheet = Image.new('RGB', (cols * cell, rows * (cell + 18)), 'white')
draw = ImageDraw.Draw(sheet)
for i, f in enumerate(files):
    im = Image.open(f).convert('RGB')
    im.thumbnail((cell, cell))
    x, y = i % cols * cell, i // cols * (cell + 18)
    draw.text((x + 4, y + 3), Path(f).parent.name + '/' + Path(f).stem, fill='black')
    sheet.paste(im, (x, y + 18))
sheet.save(out)
