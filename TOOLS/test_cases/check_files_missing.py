"""Every file the game asks for is on the server: the refused and failed requests its recordings kept (languages have their own check).

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kit import Result, Slot, run_one  # noqa: E402

BUG = "NEW"
BUG_OF = {"slot_milk": "BUG-01", "slot_halloween_coin": "BUG-08"}


def _refused(run: Path) -> set[str]:
    errors = run / "http_errors.txt"
    if not errors.exists():
        return set()
    return {line for line in errors.read_text(encoding="utf-8").splitlines() if "/translations/" not in line and line.strip()}


def check(slot: Slot) -> Result:
    if not slot.runs:
        return Result("not_run", "no recording of this slot")
    missing, where = set(), ""
    for run in slot.runs:
        lines = _refused(run)
        if lines:
            missing |= lines
            where = slot.relative(run / "http_errors.txt")
    if missing:
        newest = slot.runs[-1]  # kit orders them by time
        fact = f"{len(_refused(newest))} file(s) refused in the newest recording, {len(missing)} across {len(slot.runs)} recording(s)"
        return Result("fail", fact, where, BUG_OF.get(slot.name, ""))
    if not slot.recorded:  # empty or unreadable captures say nothing about the game's files
        return Result("not_run", "every recording of this slot is empty: the game was never opened")
    return Result("pass", f"no refused file in {len(slot.recorded)} recording(s)", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
