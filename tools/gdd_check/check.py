"""Every recording against the expected file of its slot (the GDD), and every config against itself.

    py -3.14 -I -X utf8 tools/gdd_check/check.py [<folder of recordings>...] [--expected <dir>] [--out <csv>]

A line is a place to read, not a bug. Exit 0 nothing differs, 1 something does, 2 a config had no expected file or nothing was checked.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gdd_check.export import BASE, EXPECTED_DIR, RECORDINGS, expected, recorded  # noqa: E402
from gdd_check.selfcheck import Finding, findings, same_build  # noqa: E402

OUT = BASE / "tools/testdata/testing" / "gdd_check_result.csv"
NOT_COMPARED = ("build", "currency", "recorded")


def differences(against: dict, data: dict) -> list[Finding]:
    """What a recording's config says that the expected block does not."""
    actual = expected(data)
    if against.get("build") != actual["build"]:
        return [Finding("GDD-stale", f"expected file is of build {against.get('build')}, the game is {actual['build']}")]
    found = []
    for field, value in actual.items():
        if field in NOT_COMPARED:
            continue
        wanted = against.get(field)
        if wanted is None:
            if value is not None:
                found.append(Finding("GDD-not-checked", field))
        elif wanted != value:
            found.append(Finding(f"GDD-{field}", _where(wanted, value)))
    return found


def _where(wanted: object, value: object) -> str:
    """The changed keys of a table, else both values, cut to a readable length."""
    if isinstance(wanted, dict) and isinstance(value, dict):
        changed = sorted(k for k in wanted.keys() | value.keys() if wanted.get(k) != value.get(k))
        return "; ".join(f"{k}: expected {wanted.get(k)}, got {value.get(k)}" for k in changed)[:300]
    return f"expected {wanted}, got {value}"[:300]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="check.py")
    parser.add_argument("roots", nargs="*", type=Path)
    parser.add_argument("--expected", type=Path, default=EXPECTED_DIR)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    rows: Counter[tuple[str, str, str, str]] = Counter()
    newest: dict[tuple[str, str], dict] = {}
    checked = 0
    unchecked: set[str] = set()
    for _, _, data in recorded(args.roots or list(RECORDINGS)):
        slot, currency = data["game"]["game"], data["game"].get("currency")
        newest[(slot, currency)] = data
        file = args.expected / f"{slot}.json"
        block = json.loads(file.read_text(encoding="utf-8")).get(currency) if file.is_file() else None
        if block is None:
            rows[(slot, currency, "GDD-not-checked", "no expected file for this slot and currency")] += 1
            unchecked.add(f"{slot} {currency}")
            continue
        checked += 1
        for finding in differences(block, data):
            rows[(slot, currency, finding.code, finding.detail)] += 1
    for (slot, currency), data in sorted(newest.items()):
        for finding in findings(data):
            rows[(slot, currency, finding.code, finding.detail)] += 1
    for finding in same_build([(slot, data) for (slot, _), data in sorted(newest.items())]):
        rows[("*", "*", finding.code, finding.detail)] += 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["slot", "currency", "code", "detail", "times"])
        writer.writerows([*key, count] for key, count in sorted(rows.items()))
    bad = [key for key in rows if key[2] != "GDD-not-checked"]
    for slot, currency, code, detail in sorted(bad):
        print(f"{slot} {currency} {code}: {detail}")
    print(f"{checked} configs compared with an expected file, {len(newest)} slot and currency pairs, {len(bad)} findings")
    if unchecked:
        print(f"not compared, no expected file: {', '.join(sorted(unchecked))}")
    if unchecked or not checked:
        return 2
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
