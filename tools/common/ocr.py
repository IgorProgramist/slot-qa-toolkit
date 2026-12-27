"""The text of pictures, read on this machine (RapidOCR, no network), so a screenshot is read by code and not by eye.

    py -3.14 -I -X utf8 tools/common/ocr.py <picture or folder>... [--find <regex>]

One line per picture: "<path>: text | text". --find keeps only the matching texts (and the pictures that have them).
Exit 0 read (with --find: something matched), 1 nothing matched or a picture was not read, 2 usage or no picture.
"""

import argparse
import functools
import importlib.util
import re
import sys
from collections.abc import Callable
from pathlib import Path

PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
Reader = Callable[[Path], list[str]]


@functools.cache
def _engine():
    from rapidocr import RapidOCR  # loaded only when a picture is read: it brings a model of 30 MB

    return RapidOCR(params={"Global.log_level": "error"})


def _read_lines(path: Path) -> list[str]:
    return list(_engine()(str(path)).txts or [])


def picture_reader() -> Reader | None:
    """The function that reads a picture, or None where RapidOCR is not installed."""
    return _read_lines if importlib.util.find_spec("rapidocr") else None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="ocr.py")
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--find", type=re.compile)
    args = parser.parse_args(argv)
    pictures = [p for path in args.paths for p in (sorted(path.rglob("*")) if path.is_dir() else [path])
                if p.suffix.lower() in PICTURES]
    reader = picture_reader()
    if not pictures or not reader:
        print("no picture to read" if reader else "rapidocr is not installed", file=sys.stderr)
        return 2
    matched, broken = False, False
    for picture in pictures:
        try:
            lines = reader(picture)
        except Exception as error:  # a picture that cannot be opened is said, the others are still read
            print(f"{picture.as_posix()}: not read ({type(error).__name__})")
            broken = True
            continue
        if args.find:
            lines = [line for line in lines if args.find.search(line)]
            if not lines:
                continue
        matched = True
        print(f"{picture.as_posix()}: {' | '.join(lines)}")
    return 1 if broken or not matched else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
