"""The "My bets" window against the recorded rounds: how many rows, the win of each (times the bet) and its time.

    py -3.14 -I -X utf8 TOOLS/qa_tools/history_check.py <walk folder of screens.mjs>...

Reads my_bets.txt and run/frames.jsonl of each folder. Exit 0 all agree, 1 a difference or nothing compared.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, tzinfo
from decimal import Decimal
from pathlib import Path

ROW = re.compile(r"- text: (\d\d:\d\d(?: [AP]M)?) (—|×([\d.,]+))")


def parse_rows(shown: str) -> list[tuple[str, Decimal]]:
    """(time as shown, win as a multiple of the bet), newest first."""
    return [(time, Decimal(times.replace(",", ".")) if times else Decimal(0)) for time, _, times in ROW.findall(shown)]


def rounds(frames: Path, zone: tzinfo | None = None, until: datetime | None = None) -> list[tuple[datetime, Decimal]]:
    """(local time, win as a multiple of the bet) of every answered spin up to `until`, newest first."""
    played = []
    for line in filter(None, frames.read_text(encoding="utf-8").splitlines()):
        frame = json.loads(line)
        payload = frame.get("payload", "")
        if frame.get("dir") != "in" or '"event":"spin"' not in payload.replace(" ", ""):
            continue
        answer = json.loads(payload[payload.index("[") :])[0]
        data = answer.get("data") or {}
        if not answer.get("status", True) or not data.get("bet"):
            continue
        at = datetime.fromisoformat(frame["ts"].replace("Z", "+00:00")).astimezone(zone)
        if until is not None and at > until:
            continue
        played.append((at, Decimal(str(data.get("win", 0))) / Decimal(str(data["bet"]))))
    return played[::-1]


def compare(shown: list[tuple[str, Decimal]], played: list[tuple[str, Decimal]]) -> list[str]:
    if not shown or not played:
        return ["no row or no round: nothing was compared"]
    found = []
    if len(shown) != len(played):
        found.append(f"{len(played)} rounds played, {len(shown)} rows in the history")
    for row, ((shown_time, shown_win), (at, win)) in enumerate(zip(shown, played), 1):
        time = at.strftime("%I:%M %p" if shown_time.endswith("M") else "%H:%M")  # the window keeps the clock of its language
        if shown_time != time:
            found.append(f"row {row}: time {shown_time}, the recording says {time}")
        if abs(shown_win - win) >= Decimal("0.01"):
            found.append(f"row {row}: win x{shown_win}, the recording says x{win:.2f}")
    return found


def main(argv: list[str]) -> int:
    failed = not argv
    for folder in map(Path, argv):
        window, frames = folder / "my_bets.txt", folder / "run" / "frames.jsonl"
        if not (window.is_file() and frames.is_file()):
            print(f"{folder.name}: no my_bets.txt or frames.jsonl, not compared")
            failed = True
            continue
        read_at = datetime.fromtimestamp(window.stat().st_mtime).astimezone()  # later rounds are not in the window
        shown, played = parse_rows(window.read_text(encoding="utf-8")), rounds(frames, until=read_at)
        found = compare(shown, played)
        failed |= bool(found)
        print(f"{folder.name}: {len(shown)} rows, {len(played)} rounds: {'; '.join(found) or 'agree'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
