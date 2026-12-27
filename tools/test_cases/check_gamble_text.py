"""A rule that says something is not gambled says so in every language.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re

from kit import TOOLS  # noqa: E402,F401  (puts TOOLS on the path)
from locale_check.check import NEGATION  # noqa: E402
from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-04"


def check(slot: Slot) -> Result:
    english = slot.langs.get("en", {})
    keys = [key for key, text in english.items() if "not gambled" in str(text)]
    if not keys:
        return Result("not_applicable" if english else "not_run", "no rule of this slot forbids a gamble")
    lost = [f"{code}:{key}" for code, texts in slot.langs.items() if code != "en"
            for key in keys if key in texts and words_missing(code, str(texts[key]))]
    compared = sum(key in texts and code in NEGATION for code, texts in slot.langs.items() if code != "en" for key in keys)
    if lost:
        return Result("fail", "the ban is gone in " + ", ".join(lost), slot.lang_root)
    if not compared:
        return Result("not_run", "no translation of the rule was fetched")
    return Result("pass", f"{len(keys)} rule(s) forbid it in every language read", slot.lang_root)


def words_missing(code: str, text: str) -> bool:
    words = NEGATION.get(code)
    return bool(words) and not re.search(words, text, re.IGNORECASE)


if __name__ == "__main__":
    sys.exit(run_one(check))
