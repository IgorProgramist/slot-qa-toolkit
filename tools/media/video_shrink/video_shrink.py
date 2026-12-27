"""Make screen recordings small enough to send: each video gets an H.264 mp4 beside it. The source stays.

    py -3.14 -I video_shrink.py <file or folder> [--crf 30] [--height 720]

A copy that is not smaller, or that does not have the length of its source, is thrown away. A copy made earlier is
not overwritten. Needs ffmpeg and ffprobe on PATH. Exit 0 all fine, 1 a file failed, 2 there was nothing to do.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

VIDEO = {".webm", ".mp4", ".mov", ".mkv"}
SUFFIX = "_small"


@dataclass(frozen=True)
class Result:
    source: Path
    target: Path
    status: str  # shrunk, kept, exists, failed
    reason: str = ""


def duration(path: Path) -> float:
    done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True, check=True)
    return float(done.stdout.strip())


def shrink(source: Path, crf: int = 30, height: int = 720) -> Result:
    stem = source.stem
    if any(p.stem == stem and p.suffix != source.suffix for p in source.parent.iterdir() if p.is_file()):
        stem = f"{stem}_{source.suffix.lstrip('.').lower()}"  # a.webm and a.mp4 must not share one copy
    target = source.with_name(f"{stem}{SUFFIX}.mp4")
    if target.exists():
        return Result(source, target, "exists")
    handle, name = tempfile.mkstemp(prefix=f"{source.stem}_", suffix=".part.mp4", dir=source.parent)  # our own file only
    os.close(handle)
    part = Path(name)
    try:
        length = duration(source)
        # -2 and the trunc keep both sides even, which the common players need.
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-c:v", "libx264", "-preset", "medium",
                        "-crf", str(crf), "-vf", f"scale=-2:'trunc(min({height},ih)/2)*2'", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "-c:a", "aac", str(part)], capture_output=True, text=True, check=True)
        if abs(duration(part) - length) > 0.5:
            return Result(source, target, "failed", "the copy does not have the length of the source")
        if part.stat().st_size >= source.stat().st_size:
            return Result(source, target, "kept", "the copy would not be smaller")
        part.replace(target)
        return Result(source, target, "shrunk")
    except (subprocess.CalledProcessError, ValueError, OSError) as error:
        detail = (getattr(error, "stderr", "") or str(error)).strip().splitlines()
        return Result(source, target, "failed", detail[-1] if detail else type(error).__name__)
    finally:
        part.unlink(missing_ok=True)


def _videos(place: Path) -> list[Path]:
    if place.is_file():
        return [place]
    return sorted(p for p in place.rglob("*") if p.suffix.lower() in VIDEO and not p.stem.endswith((SUFFIX, ".part")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("place", type=Path)
    parser.add_argument("--crf", type=int, default=30, help="quality: smaller number, better and bigger (default 30)")
    parser.add_argument("--height", type=int, default=720, help="a taller picture is scaled down to this (default 720)")
    args = parser.parse_args(argv)
    videos = _videos(args.place) if args.place.exists() else []
    if not videos:
        print(f"no video in {args.place}", file=sys.stderr)
        return 2
    failed = 0
    for source in videos:
        result = shrink(source, args.crf, args.height)
        failed += result.status == "failed"
        sizes = f"{source.stat().st_size / 1e6:.1f} MB"
        if result.status == "shrunk":
            sizes += f" -> {result.target.stat().st_size / 1e6:.1f} MB"
        print(f"{result.status}  {source}  {sizes}  {result.reason}".rstrip(), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
