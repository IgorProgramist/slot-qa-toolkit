"""One folder of screenshots by game, screen ratio and language, as small JPEGs, the same picture only once.

    py -3.14 -I -X utf8 tools/shots/collect.py --walk <screen walks> --ratios <window matrix runs> --out <dir>

The walk folders are named screens_<slot>_<lang> (the main screen of each), the matrix folders <slot>_<desktop|phone>
(game_<size>.png of each window). Writes games/, languages/by-language/, languages/collages/ and index.html.
"""

import argparse
import hashlib
import re
import sys
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.ratio import label  # noqa: E402

QUALITY = 60
BAND = 28  # the line of a collage that names the languages
DEVICE = {"phone": "touch", "desktop": "desktop"}  # the "phone" run also opens tablet windows
WALK = re.compile(r"screens_(?P<slot>slot_\w+?)_(?P<lang>[a-z]{2})$")
MATRIX = re.compile(r"(?P<slot>slot_\w+?)_(?P<on>desktop|phone)$")


def folder_of(width: int, height: int) -> str:
    """The ratio as a folder name: "4x3", or "approx_9x18" when the window is not exactly it."""
    return label(width, height).split(" ")[0].replace("≈", "approx_").replace(":", "x")


def _sources(walk: Path, ratios: Path) -> list[tuple[Path, str, str, str]]:
    """(picture, slot, language, device); an empty device means the main screen of a language walk."""
    found = []
    for folder in sorted(walk.glob("screens_*")):
        if (name := WALK.match(folder.name)) and (folder / "main.png").is_file():
            found.append((folder / "main.png", name["slot"], name["lang"], ""))
    for folder in sorted(ratios.glob("slot_*")):
        if name := MATRIX.match(folder.name):
            found += [(p, name["slot"], "en", name["on"]) for p in sorted(folder.glob("game_*.png"))]
    return found


def _save(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "JPEG", quality=QUALITY, optimize=True)


def collect(walk: Path, ratios: Path, out: Path) -> int:
    seen: set[tuple[str, str]] = set()  # the same bytes once in one folder; another language keeps its own file
    saved: list[str] = []
    languages: dict[tuple[str, int, int], list[tuple[str, Path]]] = {}
    for source, slot, lang, on in _sources(walk, ratios):
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        with Image.open(source) as image:
            width, height = image.size
            ratio = folder_of(width, height)
            name = f"{slot}_{ratio}_{lang}_{width}x{height}" + (f"_{DEVICE[on]}" if on else "") + ".jpg"
            folder = f"games/{slot}/{ratio}" if on else f"languages/by-language/{lang}/{ratio}"
            if (folder, digest) in seen:
                continue
            seen.add((folder, digest))
            while f"{folder}/{name}" in saved:  # another picture already has this name
                name = f"{name[:-4]}_2.jpg"
            _save(image.convert("RGB"), out / folder / name)
        saved.append(f"{folder}/{name}")
        if not on:
            languages.setdefault((slot, width, height), []).append((lang, source))
    for (slot, width, height), tiles in sorted(languages.items()):
        sheet = Image.new("RGB", (width * len(tiles), height + BAND), "black")
        draw = ImageDraw.Draw(sheet)
        for index, (lang, source) in enumerate(sorted(tiles)):
            with Image.open(source) as tile:
                sheet.paste(tile.convert("RGB"), (index * width, BAND))
            draw.text((index * width + 10, 8), lang, fill="white")
        path = f"languages/collages/{folder_of(width, height)}/{width}x{height}-{slot}.jpg"
        _save(sheet, out / path)
        saved.append(path)
    if saved:
        _index(out, saved)
    return len(saved)


def _index(out: Path, saved: list[str]) -> None:
    groups: dict[str, list[str]] = {}
    for path in sorted(saved):
        groups.setdefault(path.rpartition("/")[0], []).append(path)
    body = "".join(f"<h2>{escape(folder)}</h2><ul>" + "".join(
        f'<li><a href="{escape(p)}">{escape(p.rpartition("/")[2])}</a></li>' for p in paths) + "</ul>"
        for folder, paths in groups.items())
    (out / "index.html").write_text(
        f'<!DOCTYPE html><html lang="uk"><meta charset="utf-8"><title>Скріншоти</title><h1>Скріншоти</h1>{body}</html>\n',
        encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for flag in ("--walk", "--ratios", "--out"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(argv)
    count = collect(args.walk, args.ratios, args.out)
    if not count:
        print(f"no pictures in {args.walk} or {args.ratios}", file=sys.stderr)
        return 2
    size = sum(p.stat().st_size for p in args.out.rglob("*.jpg"))
    print(f"{count} pictures, {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
