"""Free spins pay what the rules say about the wild multiplier (main reading): every recorded bonus recounted.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import TOOLS  # noqa: E402,F401
from full import _bonus_stats  # noqa: E402
from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-02"


def check(slot: Slot) -> Result:
    if not slot.frames:
        return Result("not_run", "no recording of this slot")
    stats = _bonus_stats(slot.frames)
    if not stats["bonuses"]:
        return Result("not_run", "no free-spin bonus was recorded")
    if stats["bonus_bad"] or stats["under"]:
        fact = f"{stats['bonus_bad']} of {stats['bonuses']} bonuses overpaid, {stats['wins_bad']} of {stats['wins']} wins, {stats['overpaid']} USD"
        fact += f"; {stats['under']} wins paid below the rules" if stats["under"] else ""
        return Result("fail", fact, slot.relative(slot.frames[-1].parent.parent))
    judged = stats["wins"] - stats["unjudged"]
    if not judged:
        return Result("not_run", "no win of the recorded bonuses could be judged")
    fact = f"{judged} of {stats['wins']} wins of {stats['bonuses']} bonuses recounted"
    return Result("pass", fact, slot.relative(slot.frames[-1].parent.parent))


if __name__ == "__main__":
    sys.exit(run_one(check))
