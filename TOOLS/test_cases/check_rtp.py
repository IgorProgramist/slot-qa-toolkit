"""The RTP is the same everywhere it is stated: the two places of the config and any percentage of the rules texts.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails

This compares statements with each other. It does not confirm the RTP: that takes far more spins than a demo gives.
"""

import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, run_one  # noqa: E402

BUG = "generic"

RTP_WORDS = re.compile(r"(?i)\brtp\b|return to player")
PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def check(slot: Slot) -> Result:
    if not slot.data:
        return Result("not_run", "no initial_state was recorded")
    game = slot.data.get("game") or {}
    places = {name: (game.get(name.split(".")[0]) or {}).get("rtp") for name in ("math.rtp", "settings.rtp")}
    stated = {name: Decimal(str(value)) * 100 for name, value in places.items() if value is not None}
    if not stated:
        return Result("not_run", "the config states no RTP")
    if len(set(stated.values())) > 1:
        return Result("fail", ", ".join(f"{name} {value.normalize():f}%" for name, value in stated.items()), slot.evidence)
    percent = next(iter(stated.values()))
    said = [(key, found) for key, text in slot.langs.get("en", {}).items() if RTP_WORDS.search(str(text))
            for found in PERCENT.findall(str(text))]
    wrong = [f"{key} says {found}%" for key, found in said if Decimal(found.replace(",", ".")) != percent]
    if wrong:
        return Result("fail", f"the config states {percent.normalize():f}%: {'; '.join(wrong)}", slot.lang_root)
    texts = f"{len(said)} number(s) of the texts agree" if said else "the texts state no number"
    return Result("pass", f"{percent.normalize():f}% in {len(stated)} of 2 places of the config; {texts}", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
