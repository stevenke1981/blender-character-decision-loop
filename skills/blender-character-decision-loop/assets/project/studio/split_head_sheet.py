"""Split one combined multi-view head reference sheet (3x2 or 2x2 grid) into individual studio/refs/*.png views.

Usage:
  python split_head_sheet.py SHEET_IMAGE [--layout 3x2|2x2] [--out refs] [--margin 0.02] [--order front,left,right,back,top,bottom]

Default 3x2 order (row-major, left-to-right, top-to-bottom):
  front, left, right, back, top, bottom
Default 2x2 order:
  front, left, back, right
"""
import argparse
from pathlib import Path

from PIL import Image


DEFAULT_ORDERS = {
    "3x2": ("front", "left", "right", "back", "top", "bottom"),
    "2x2": ("front", "left", "back", "right"),
}


def parse_args():
    ap = argparse.ArgumentParser(description="Split a combined head reference sheet into individual view PNGs.")
    ap.add_argument("sheet", type=Path, help="Path to the combined head reference sheet image.")
    ap.add_argument("--layout", choices=("3x2", "2x2"), default="3x2", help="Grid layout (cols x rows).")
    ap.add_argument("--out", type=Path, default=Path("refs"), help="Output directory for view PNGs.")
    ap.add_argument("--margin", type=float, default=0.02, help="Fractional inner margin trimmed from each cell edge (0..0.15).")
    ap.add_argument("--order", type=str, default="", help="Comma-separated view names in row-major order.")
    return ap.parse_args()


def split_sheet(sheet: Path, layout: str, out_dir: Path, margin: float, order: tuple[str, ...]) -> list[Path]:
    cols, rows = (int(x) for x in layout.split("x"))
    if len(order) != cols * rows:
        raise ValueError(f"Expected {cols * rows} view names for layout {layout}, got {len(order)}: {order}")
    if not (0.0 <= margin <= 0.15):
        raise ValueError("--margin must be between 0.0 and 0.15")

    im = Image.open(sheet).convert("RGB")
    cell_w = im.width / cols
    cell_h = im.height / rows
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for idx, name in enumerate(order):
        r, c = divmod(idx, cols)
        x0 = round((c + margin) * cell_w)
        y0 = round((r + margin) * cell_h)
        x1 = round((c + 1 - margin) * cell_w)
        y1 = round((r + 1 - margin) * cell_h)
        crop = im.crop((x0, y0, x1, y1))
        dest = out_dir / f"{name.strip()}.png"
        crop.save(dest, format="PNG")
        saved.append(dest)
        print(f"SPLIT {name.strip()}: ({x0},{y0})-({x1},{y1}) -> {dest} {crop.size}")
    return saved


def main():
    args = parse_args()
    order = tuple(x.strip() for x in args.order.split(",") if x.strip()) if args.order else DEFAULT_ORDERS[args.layout]
    split_sheet(args.sheet, args.layout, args.out, args.margin, order)


if __name__ == "__main__":
    main()
