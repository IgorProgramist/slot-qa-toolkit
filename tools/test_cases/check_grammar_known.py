"""The exact wrong phrases already found, searched in every slot of the same family, and any word said twice.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-03, BUG-06"


WRONG = {
    "es": ("a el calcet", "las tres calcetines", "Esas calcetines", "Una calcetín", "las calcetines"),
    "uk": ("Шкарпетка не можна", "зайвий золото"),
}


# "de de", "та та": the same lowercase word twice with only a space between.
TWICE = re.compile(r"(?<![^\s(«\"¿¡])([^\W\d_]{2,}) \1(?![^\s.,;:!?)»\"])")


def _twice(slot: Slot) -> list[str]:
    return [f"{code}: «{match[1]} {match[1]}» ({key})" for code, texts in slot.langs.items() if code != "en"
            for key, text in texts.items() for match in TWICE.finditer(str(text)) if match[1].islower()]


def check(slot: Slot) -> Result:
    read = sorted(code for code in slot.langs if code != "en")
    if not read:
        return Result("not_run", "no translation of this slot was fetched")
    found = [f"{code}: {phrase}" for code in read for phrase in WRONG.get(code, ())
             if any(phrase.casefold() in str(text).casefold() for text in slot.langs[code].values())]
    found += _twice(slot)
    if found:
        return Result("fail", "; ".join(found), slot.lang_root)
    return Result("pass", f"no known wrong phrase and no doubled word in {', '.join(read)}", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
