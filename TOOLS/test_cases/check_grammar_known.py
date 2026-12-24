"""The exact wrong phrases already found, searched in every slot of the same family.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-03, BUG-06"


WRONG = {
    "es": ("a el calcet", "las tres calcetines", "Esas calcetines", "Una calcetín", "las calcetines"),
    "uk": ("Шкарпетка не можна", "зайвий золото"),
}


def check(slot: Slot) -> Result:
    read = [code for code in WRONG if code in slot.langs]
    if not read:
        return Result("not_run", "no es or uk file for this slot")
    found = [f"{code}: {phrase}" for code in read for phrase in WRONG[code]
             if any(phrase.casefold() in str(text).casefold() for text in slot.langs[code].values())]
    if found:
        return Result("fail", "; ".join(found), slot.lang_root)
    return Result("pass", f"none of the known wrong phrases in {', '.join(read)}", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
