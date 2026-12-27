"""The verdicts ui_cases.mjs measured in the game, written into screen_verdicts.csv; other rows stay.

    py -3.14 -I -X utf8 tools/test_cases/ui_verdicts.py <folder of runs>
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE  # noqa: E402
from screen_verdicts import FILE, Verdict  # noqa: E402

FIELDS = list(Verdict.__dataclass_fields__)
CHECK = "ui_cases"


def merge(runs: Path, table: Path = BASE / FILE) -> int:
    new = {}
    for found in sorted(Path(runs).rglob("ui_cases.json")):
        data = json.loads(found.read_text(encoding="utf-8"))
        for row in data["rows"]:
            new[data["slot"], row["case_key"]] = dict.fromkeys(FIELDS, "") | row | {"slot": data["slot"], "check": CHECK}
    with table.open(encoding="utf-8-sig", newline="") as handle:
        kept = [row for row in csv.DictReader(handle) if (row["slot"], row["case_key"]) not in new or row["check"] != CHECK]
    with table.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows([*kept, *new.values()])
    return len(new)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    written = merge(Path(argv[0]))
    print(f"{written} verdict(s) written")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
