"""Which slots each bug is on: the failing rows of results.csv and of the screen verdicts.

    py -3.14 -I tools/test_cases/bug_slots.py        # writes tools/testdata/testing/test_cases/bug_slots.csv

A failing check without a bug number is a finding to look at: NEW:<check>.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE  # noqa: E402
from screen_verdicts import Verdict, load  # noqa: E402

FOLDER = BASE / "tools/testdata/testing" / "test_cases"


def matrix(results: list[dict], verdicts: list[Verdict]) -> dict[str, list[str]]:
    found: dict[str, set[str]] = {}
    failing = [(row["slot"], row["bug"], row["check"]) for row in results if row["status"] == "fail"]
    failing += [(v.slot, v.bug, v.check) for v in verdicts if v.status == "fail"]
    for slot, bugs, check in failing:
        named = [bug.strip() for bug in bugs.split(",") if bug.strip() not in ("", "generic", "NEW")]
        for bug in named or [f"NEW:{check}"]:
            found.setdefault(bug, set()).add(slot)
    return {bug: sorted(found[bug]) for bug in sorted(found)}


def write(found: dict[str, list[str]], out: Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("bug", "slots", "count"))
        writer.writerows((bug, " ".join(slots), len(slots)) for bug, slots in found.items())
    return out


def main() -> int:
    with (FOLDER / "results.csv").open(encoding="utf-8-sig", newline="") as handle:
        results = list(csv.DictReader(handle))
    found = matrix(results, load())
    for bug, slots in found.items():
        print(f"{bug:32} {len(slots):2}  {' '.join(slots)}")
    print(write(found, FOLDER / "bug_slots.csv"))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
