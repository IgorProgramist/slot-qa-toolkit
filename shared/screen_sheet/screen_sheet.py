"""One picture that shows every screenshot of a folder, in order, each with its file name.

    py -3.14 -I screen_sheet.py <folder> [--out sheet.png] [--cols 4] [--cell 360]

The grid idea is from an After Effects contact sheet tool. An existing file is not
overwritten and an earlier contact_sheet*.png is not put on the sheet. Exit 0 done, 2 nothing done.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
LABEL = 20
BACKGROUND = (30, 30, 30)


def natural_order(files: list[Path]) -> list[Path]:
    """spin_2 before spin_10."""
    return sorted(files, key=lambda p: [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", p.name)])


def build(files: list[Path], out: Path, cols: int = 4, cell: int = 360) -> Path:
    rows = (len(files) + cols - 1) // cols
    sizes = []
    for path in files:
        with Image.open(path) as source:
            sizes.append(source.size)
    # A row is as high as the tallest picture needs, so wide screenshots leave no empty bands.
    high = max(min(cell, cell * height // width) for width, height in sizes)
    sheet = Image.new("RGB", (cols * cell, rows * (high + LABEL)), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    for index, path in enumerate(files):
        row, col = divmod(index, cols)
        left, top = col * cell, row * (high + LABEL)
        with Image.open(path) as source:
            picture = source.convert("RGB")
        picture.thumbnail((cell, high), Image.Resampling.LANCZOS)
        sheet.paste(picture, (left + (cell - picture.width) // 2, top + (high - picture.height) // 2))
        draw.text((left + 4, top + high + 2), path.name[: cell // 8], fill=(220, 220, 220), font=font)
    sheet.save(out)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cols", type=int, default=4)
    parser.add_argument("--cell", type=int, default=360)
    args = parser.parse_args(argv)
    out = args.out or args.folder / "contact_sheet.png"
    files = natural_order([p for p in args.folder.glob("*") if p.suffix.lower() in PICTURES
                           and not p.name.startswith("contact_sheet") and p.resolve() != out.resolve()])
    if not files:
        print(f"no pictures in {args.folder}", file=sys.stderr)
        return 2
    if out.exists():
        print(f"{out} exists: give another --out", file=sys.stderr)
        return 2
    build(files, out, max(1, args.cols), max(40, args.cell))
    print(f"{len(files)} pictures -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
