"""Verdicts read from screens (tools/testdata/testing/test_cases/screen_verdicts.csv), each next to its picture.

    py -3.14 -I tools/test_cases/screen_verdicts.py        # reads the file, exit 1 when a row cannot be trusted

A row whose picture is missing or empty, or whose slot or status is unknown, is refused by name: a verdict nobody can
look at is not a verdict.
"""

from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE, slots  # noqa: E402

FILE = Path("tools/testdata/testing") / "test_cases" / "screen_verdicts.csv"
STATUSES = ("pass", "fail", "not_applicable")


@dataclass(frozen=True)
class Verdict:
    slot: str
    check: str
    case_key: str
    bug: str
    status: str
    fact: str
    picture: str


def load(base: Path = BASE) -> list[Verdict]:
    """Every row of the file (`picture` is relative to the worklog); no file means no verdict."""
    path = Path(base) / FILE
    if not path.exists():
        return []
    known = {slot.name for slot in slots(Path(base))}
    found = []
    # The package holds the recordings without their pictures: there a missing picture is not a lost one.
    evidence = Path(base) / "tools/testdata/deployment/report/evidence"
    unshipped = evidence.is_dir() and next(evidence.rglob("*.png"), None) is None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            verdict = Verdict(**{field: (row.get(field) or "").strip() for field in Verdict.__dataclass_fields__})
            picture = Path(base) / verdict.picture
            if verdict.slot not in known:
                raise ValueError(f"row {number}: unknown slot {verdict.slot!r}")
            if verdict.status not in STATUSES:
                raise ValueError(f"row {number}: unknown status {verdict.status!r}")
            if not verdict.picture or not unshipped and (not picture.is_file() or not picture.stat().st_size):
                raise ValueError(f"row {number}: the picture {verdict.picture!r} is missing or empty")
            found.append(verdict)
    return found


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        verdicts = load()
    except ValueError as error:
        print(error)
        return 1
    for verdict in verdicts:
        print(f"{verdict.slot:24} {verdict.check:28} {verdict.status:14} {verdict.fact}")
    print(f"{len(verdicts)} verdict(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
