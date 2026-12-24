"""The Double Chance or Bonus Chance of a slot is one number in all its texts.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-13"


CHANCE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:×|x\b|times\b)\s*(?:more often|chance)")


def check(slot: Slot) -> Result:
    english = slot.langs.get("en", {})
    if not english:
        return Result("not_run", "no English file for this slot")
    said: dict[str, list[str]] = {}
    for key, text in english.items():
        for number in CHANCE.findall(str(text)):
            said.setdefault(number, []).append(key)
    if not said:
        return Result("not_applicable", "no text promises a bonus chance")
    if len(said) > 1:
        return Result("fail", "; ".join(f"{n}× in {', '.join(keys)}" for n, keys in sorted(said.items())), slot.lang_root)
    [number] = said
    return Result("not_run", f"texts say {number}×; the button is a picture: compare it on a screenshot", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
