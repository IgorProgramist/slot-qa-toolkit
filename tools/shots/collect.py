"""The pictures of the gallery walks in the layout of the package, as JPEGs made by ffmpeg.

    py -3.14 -I -X utf8 tools/shots/collect.py --raw tools/testdata/testing/f08_gallery --out tools/testdata/deployment/screenshots

Raw: games/<slot>/<cell>/ and languages/<lang>/<slot>/ (01.png ... with states.json), features/videos/ of the bonus buys.
Writes games/<game>/<cell>/, languages/by-language/<lang>/<game>/, languages/collages/games/<game>.jpg (one screen in
every language), languages/collages/features/<function>.jpg (the games side by side) and manifest.json (how many in each
folder and why when under 10). A screen is left out as a repeat only when it is the same pixels as one already in the
folder, or nearly so and of the same state; nothing is padded. games/ and languages/ of the out folder are made anew.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
NAMES = {"slot_milk": "milk_runners", "slot_glifo": "glifo_ways", "slot_joker_coin2": "joker_coin_extra_row"}
FEATURES = {"store": ("store",), "paytable": ("paytable_top",), "menu": ("menu",), "history": ("my_bets",),
            "how_to_play": ("how_to_play",), "bet_panel": ("bet_panel",)}
# share of the points of a small grey copy that may change: a dialog's few lines of text are about 0.01 of a screen
EXACT, NEAR = 0.001, 0.02
TILE, BAND = 480, 26


def game(slot: str) -> str:
    return NAMES.get(slot, slot.removeprefix("slot_"))


def read_text(path: Path) -> str:
    """The words on a picture, for the one question whether it asks to turn the screen."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from common.ocr import picture_reader

    reader = picture_reader()
    return " ".join(reader(path)) if reader else ""


def _small(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("L").resize((64, 64))


def _changed(a: Image.Image, b: Image.Image) -> float:
    counts = ImageChops.difference(a, b).histogram()
    return sum(counts[25:]) / sum(counts)


def _jpg(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(source), "-q:v", "3", str(target)], check=True)
    with Image.open(target) as image:  # the package is mostly pictures: quality 70 halves them, the small text still reads
        small = image.convert("RGB")
    small.save(target, quality=70, optimize=True, progressive=True)


def _shots(folder: Path) -> list[tuple[str, Path]]:
    """(state, picture) of one walk, in order."""
    listed = folder / "states.json"
    if not listed.is_file():
        return []
    return [(s["state"], folder / s["file"]) for s in json.loads(listed.read_text(encoding="utf-8"))["states"] if (folder / s["file"]).is_file()]


def _folder(shots: list[tuple[str, Path]], target: Path, found: dict, out: Path) -> dict[str, Path]:
    """Write one folder of the package; returns {state: the raw picture kept for it}."""
    seen: list[tuple[str, Image.Image]] = []
    kept: dict[str, Path] = {}
    refused = 0
    number = 0
    for state, path in shots:
        if state == "main_sideways" and "rotate your device" in read_text(path).lower():
            refused += 1
            continue
        mark = _small(path)
        if any(_changed(mark, other) <= (NEAR if state == named else EXACT) for named, other in seen):
            continue
        seen.append((state, mark))
        number += 1
        _jpg(path, target / (f"{number:02d}_sideways.jpg" if state == "main_sideways" else f"{number:02d}.jpg"))
        kept.setdefault(state, path)
    why = ""
    if number < 10:
        why = f"the game has {number} different screens in this walk"
        why += f", {refused} asked to turn the screen" if refused else ""
    found[target.relative_to(out).as_posix()] = {"count": number, "why": why}
    return kept


def _bonus_frames(raw: Path, folder: Path) -> list[tuple[str, Path]]:
    """(game, picture) of each bought bonus: the frame three quarters into its video, past the store and the intro."""
    probe = Path(FFMPEG).with_name("ffprobe" + Path(FFMPEG).suffix)
    shown = []
    for run in sorted(raw.glob("features/videos/slot_*")):
        video = next(iter(sorted(run.glob("*.webm"))), None)
        if video is None:
            continue
        length = subprocess.run([str(probe), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                capture_output=True, text=True).stdout.strip()
        if not length.replace(".", "", 1).isdigit():
            print(f"no length in {video}: left out", file=sys.stderr)
            continue
        name = game(re.sub(r"_\d{4}-\d\d-\d\d.*", "", run.name))
        still = folder / f"{name}.png"
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{float(length) * 0.75:.2f}", "-i", str(video),
                        "-frames:v", "1", str(still)], check=True)
        shown.append((name, still))
    return shown


def _sheet(tiles: list[tuple[str, Path]], columns: int, target: Path, footer: str = "") -> None:
    """Pictures side by side, each under its caption."""
    images = []
    for caption, path in tiles:
        with Image.open(path) as image:
            small = image.convert("RGB")
        small.thumbnail((TILE, TILE * 2))
        images.append((caption, small))
    height = max(image.height for _, image in images) + BAND
    rows = (len(images) + columns - 1) // columns
    sheet = Image.new("RGB", (TILE * columns, height * rows + (BAND if footer else 0)), (20, 18, 16))
    draw = ImageDraw.Draw(sheet)
    for at, (caption, image) in enumerate(images):
        x, y = (at % columns) * TILE, (at // columns) * height
        draw.text((x + 8, y + 7), caption, fill="white")
        sheet.paste(image, (x, y + BAND))
    if footer:
        draw.text((8, height * rows + 7), footer, fill=(255, 190, 120))
    with tempfile.TemporaryDirectory() as folder:
        big = Path(folder) / "sheet.png"
        sheet.save(big)
        _jpg(big, target)


def collect(raw: Path, out: Path) -> int:
    raw, out = Path(raw), Path(out)
    folders: dict[str, dict] = {}
    cells: dict[str, dict[str, Path]] = {}  # game -> state -> picture of the 16x9 walk
    if any(_shots(folder) for pattern in ("games/*/*", "languages/*/*") for folder in raw.glob(pattern)):
        for part in ("games", "languages"):
            shutil.rmtree(out / part, ignore_errors=True)
    games = {game(folder.name) for folder in raw.glob("games/*") if folder.is_dir()}
    for folder in sorted(raw.glob("games/*/*")):
        if shots := _shots(folder):
            kept = _folder(shots, out / "games" / game(folder.parent.name) / folder.name, folders, out)
            if folder.name == "16x9":
                cells[game(folder.parent.name)] = kept
    spoken: dict[str, dict[str, dict[str, Path]]] = {}  # game -> language -> state -> picture
    for folder in sorted(raw.glob("languages/*/*")):
        if shots := _shots(folder):
            lang, name = folder.parent.name, game(folder.name)
            spoken.setdefault(name, {})[lang] = _folder(shots, out / "languages" / "by-language" / lang / name, folders, out)
    if not folders:
        return 0
    if not spoken:
        print(f"no language walks in {raw}: the package will have none", file=sys.stderr)
    for name, by_lang in spoken.items():
        tiles = [(f"{lang}: {state}", states[state]) for lang, states in sorted(by_lang.items())
                 for state in ("main", "paytable_top") if state in states]
        if tiles:
            _sheet(tiles, 2, out / "languages" / "collages" / "games" / f"{name}.jpg")
    features: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as stills:
        sheets = {feature: [(name, kept[state]) for name, kept in sorted(cells.items()) for state in states if state in kept]
                  for feature, states in FEATURES.items()}
        sheets["bonus"] = _bonus_frames(raw, Path(stills))
        for feature, shown in sheets.items():
            if not shown:
                continue
            have = [name for name, _ in shown]
            lacks = sorted(games - set(have))
            _sheet(shown, 3, out / "languages" / "collages" / "features" / f"{feature}.jpg", f"not in: {', '.join(lacks)}" if lacks else "")
            features[feature] = {"games": have, "lacks": lacks}
    (out / "manifest.json").write_text(json.dumps({"folders": folders, "features": features}, indent=1) + "\n", encoding="utf-8")
    return sum(found["count"] for found in folders.values())


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for flag in ("--raw", "--out"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(argv)
    count = collect(args.raw, args.out)
    if not count:
        print(f"no pictures in {args.raw}", file=sys.stderr)
        return 2
    size = sum(p.stat().st_size for p in args.out.rglob("*.jpg"))
    print(f"{count} pictures, {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
