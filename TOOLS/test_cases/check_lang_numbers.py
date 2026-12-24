"""Every number of an English text is also in each translation of the same key (separators differ by language).

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import OFFERED, Result, Slot, run_one  # noqa: E402

BUG = "generic"

SPELLED = 10  # "reel 1", "3-of-a-kind": a translation may write such a number as a word

NUMBER = re.compile(r"\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?!\d)|\d+(?:[.,]\d+)?")
GROUPED = re.compile(r"[1-9]\d{0,2}(?:[ \u00a0\u202f.,]\d{3})+")  # "0.125" is a decimal, not a group
MARKUP = re.compile(r"\{[^{}]*\}|<[^>]*>")


def numbers(text: object) -> set[str]:
    """The numbers of a text in one spelling: no group separators, a point for decimals."""
    found = set()
    for match in NUMBER.finditer(MARKUP.sub(" ", str(text))):
        value = match[0]
        found.add(re.sub(r"\D", "", value) if GROUPED.fullmatch(value) else value.replace(",", "."))
    return found


def check(slot: Slot) -> Result:
    english = slot.langs.get("en")
    others = {code: slot.langs[code] for code in OFFERED if code != "en" and slot.langs.get(code)}
    if not english or not others:
        return Result("not_run", "no English file or no translation of this slot was fetched")
    with_numbers = {key: found for key, text in english.items() if (found := numbers(text))}
    if not with_numbers:
        return Result("not_applicable", "no English text holds a number")
    compared, wrong, words = 0, [], 0
    for code, texts in others.items():
        for key, expected in with_numbers.items():
            if key not in texts:
                continue
            compared += 1
            found = numbers(texts[key])
            if not (lost := expected - found):
                continue
            # A small whole number with no other digit in its place reads as a word, not as another number.
            if not found - expected and all(n.isdigit() and int(n) <= SPELLED for n in lost):
                words += 1
            else:
                wrong.append(f"{code}:{key} lacks {', '.join(sorted(lost))}")
    if wrong:
        return Result("fail", f"{len(wrong)} of {compared} texts differ: {'; '.join(wrong[:3])}", slot.lang_root)
    if not compared:
        return Result("not_run", "no translation holds a text with numbers")
    said = f"; {words} of them write a small number as a word (not judged)" if words else ""
    return Result("pass", f"the numbers of {compared} translated texts match{said}", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
