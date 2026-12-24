"""Make saved PNG pictures (screenshots) smaller.

    py -3.14 -I png_optimize.py <file or folder>              # in place, every pixel stays; usually a few percent
    py -3.14 -I png_optimize.py <file or folder> --lossy      # a copy <name>_small.png with 256 colours; about 70% less

Left alone: a PNG whose SHA-256 stands in a report.html beside it or one folder up (the report is bound to those
bytes; --lossy still makes a copy of it), an animated PNG and a 16-bit PNG (rewriting would change them).
Exit 0 all fine, 1 a file failed, 2 there was nothing to do.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

SUFFIX = "_small"


@dataclass(frozen=True)
class Result:
    source: Path
    target: Path
    status: str  # optimized, kept, bound, exists, failed
    reason: str = ""


def _bound(path: Path) -> bool:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    reports = (path.parent / "report.html", path.parent.parent / "report.html")
    return any(report.is_file() and digest in report.read_text(encoding="utf-8", errors="replace") for report in reports)


def _write(target: Path, data: bytes) -> None:
    """All or nothing: the bytes go into a new file beside the target, then take its name."""
    handle, name = tempfile.mkstemp(suffix=".tmp", dir=target.parent)
    os.close(handle)
    temp = Path(name)
    try:
        temp.write_bytes(data)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def _copy_with_few_colours(path: Path, image: Image.Image, colors: int) -> Result:
    target = path.with_name(f"{path.stem}{SUFFIX}.png")
    if target.exists():
        return Result(path, target, "exists")
    if image.has_transparency_data:  # only this method keeps see-through pixels
        small = image.convert("RGBA").quantize(colors, method=Image.Quantize.FASTOCTREE)
    else:
        small = image.convert("RGB").quantize(colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
    buffer = io.BytesIO()
    small.save(buffer, "PNG", optimize=True)
    if buffer.tell() >= path.stat().st_size:
        return Result(path, path, "kept", "the copy would not be smaller")
    _write(target, buffer.getvalue())
    return Result(path, target, "optimized")


def optimize(path: Path, colors: int | None = None) -> Result:
    try:
        with path.open("rb") as handle:
            header = handle.read(25)
        with Image.open(path) as image:
            if getattr(image, "n_frames", 1) > 1:
                return Result(path, path, "kept", "animated")
            if len(header) == 25 and header[24] > 8:
                return Result(path, path, "kept", "more than 8 bits per channel")
            image.load()
            if colors:
                return _copy_with_few_colours(path, image, colors)
            if _bound(path):
                return Result(path, path, "bound", "a report holds its hash")
            buffer = io.BytesIO()
            image.save(buffer, "PNG", optimize=True)
            if buffer.tell() >= path.stat().st_size:
                return Result(path, path, "kept")
            with Image.open(io.BytesIO(buffer.getvalue())) as again:
                if again.mode != image.mode or again.convert("RGBA").tobytes() != image.convert("RGBA").tobytes():
                    return Result(path, path, "kept", "rewriting it would change pixels")
        _write(path, buffer.getvalue())
        return Result(path, path, "optimized")
    except (OSError, SyntaxError, ValueError) as error:  # Pillow raises SyntaxError on some broken files
        return Result(path, path, "failed", f"{type(error).__name__}: {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("place", type=Path)
    parser.add_argument("--lossy", type=int, nargs="?", const=256, metavar="COLOURS", help="copies with a palette")
    args = parser.parse_args(argv)
    if args.place.is_file():
        files = [args.place]
    else:
        files = sorted(p for p in args.place.rglob("*.png") if not p.stem.endswith(SUFFIX)) if args.place.is_dir() else []
    if not files:
        print(f"no png in {args.place}", file=sys.stderr)
        return 2
    before = after = failed = 0
    for path in files:
        size = path.stat().st_size
        result = optimize(path, args.lossy)
        failed += result.status == "failed"
        new_size = result.target.stat().st_size if result.status == "optimized" else size
        before, after = before + size, after + new_size
        print(f"{result.status}  {path}  {size // 1024} KB -> {new_size // 1024} KB  {result.reason}".rstrip())
    saved = 100 * (before - after) / before if before else 0
    print(f"total: {len(files)} files, {before // 1024} KB -> {after // 1024} KB ({saved:.0f}% smaller)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
