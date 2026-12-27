"""Every key of the English texts is in each offered translation that exists (a missing file is check_lang_files).

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import OFFERED, Result, Slot, run_one  # noqa: E402

BUG = "NEW"


def check(slot: Slot) -> Result:
    english = slot.langs.get("en")
    others = {code: slot.langs[code] for code in OFFERED if code != "en" and slot.langs.get(code)}
    if not english or not others:
        return Result("not_run", "no English file or no translation of this slot was fetched")
    lost = {code: len(set(english) - set(texts)) for code, texts in others.items()}
    if any(lost.values()):
        missing = ", ".join(f"{code} {count} of {len(english)}" for code, count in lost.items() if count)
        return Result("fail", f"keys missing: {missing}", slot.lang_root)
    return Result("pass", f"{len(others)} translation(s) hold all {len(english)} keys", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
