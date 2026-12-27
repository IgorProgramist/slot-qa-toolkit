"""What a WebSocket recording says about the session: each field, the frame that carries it, its value masked.

    py -3.14 -I tools/qa_tools/session_facts.py <frames.jsonl>

The capture already writes `R` instead of the session id and the player uuid; long values that stay in the recording
are shown by their first four characters and length, so the table can go into a report.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.frames import read_frames  # noqa: E402
from frame_decoder.decoder import decode_frame  # noqa: E402

FIELDS = ("sid", "session", "uuid", "nickname", "clientSeed", "serverSeedHash", "maxSessionSec")
SIDES = {"in": "від сервера", "out": "від клієнта"}


@dataclass(frozen=True)
class Fact:
    name: str
    seq: int
    dir: str
    shown: str


def _shown(value: object) -> str:
    text = str(value)
    if text == "R":
        return "R: замінено інструментом до запису"
    return f"{text[:4]}… ({len(text)} символів)" if len(text) > 12 else text


def _pairs(value: object) -> Iterator[tuple[str, object]]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key, inner
            yield from _pairs(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _pairs(inner)


def facts(path: Path) -> list[Fact]:
    """The first place each known field is seen, in the order of the recording."""
    found: dict[str, Fact] = {}
    for frame in read_frames(Path(path)):
        for name, value in _pairs(decode_frame(frame).data):
            if name in FIELDS and name not in found and value not in (None, ""):
                found[name] = Fact(name, frame.seq, frame.dir, _shown(value))
    return list(found.values())


def table(rows: Iterable[Fact]) -> str:
    lines = ["| Поле | Кадр | Напрямок | Значення |", "|---|---|---|---|"]
    lines += [f"| {f.name} | {f.seq} | {SIDES[f.dir]} | {f.shown} |" for f in rows]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    rows = facts(Path(argv[0]))
    print(table(rows))
    return 0 if rows else 1  # no field at all: the recording was not a game session


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
