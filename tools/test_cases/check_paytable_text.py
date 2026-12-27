"""A text that says a symbol pays from N agrees with the paytable of the game's own config.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-12"


PAYS_FROM = re.compile(r"(\w[\w ]*?) pays from (?:just )?(two|three|2|3)\b")
PAYS_AS = re.compile(r"pays as ([\w$][\w$ ]*?)(?: for| \u00d7| x) (\d)\b")  # "pays as Bottle for 4", "... Milk \u00d7 4"
NUMBERS = {"two": 2, "three": 3, "2": 2, "3": 3}
CLAIM = re.compile(r"pays (?:as|from)\b")
A_NUMBER = re.compile(r"\d|\b(?:two|three|four|five)\b")
MARKUP = re.compile(r"\{[^{}]*\}")


def paytable(slot: Slot) -> dict:
    return slot.config.paytable if slot.config else {}


def claims_of(english: dict) -> tuple[list, list, list]:
    """(pays-from claims, pays-as claims, sentences with a number that neither pattern read)."""
    lows, lengths, unread = [], [], []
    for text in english.values():
        for sentence in re.split(r"(?<=[.!?;])\s+", MARKUP.sub(" ", str(text))):
            low = [(m[1].strip(), NUMBERS[m[2]]) for m in PAYS_FROM.finditer(sentence)]
            length = [(m[1].strip(), int(m[2])) for m in PAYS_AS.finditer(sentence)]
            lows += low
            lengths += length
            if not low and not length and CLAIM.search(sentence) and A_NUMBER.search(sentence):
                unread.append(sentence.strip())
    return lows, lengths, unread


def check(slot: Slot) -> Result:
    english = slot.langs.get("en", {})
    lows, lengths, unparsed = claims_of(english)
    if not (lows or lengths or unparsed):
        return Result("not_applicable" if english else "not_run", "no text says what a symbol pays from or as")
    names = {str(text): key.split("_", 1)[-1].split(".", 1)[-1] for key, text in english.items()
             if key.startswith(("SYM_", "symbol."))}
    table, wrong, unread = paytable(slot), [], []
    for name, said, at_length in [(n, s, False) for n, s in lows] + [(n, s, True) for n, s in lengths]:
        pays = table.get(names.get(name, ""))
        if not pays:
            unread.append(name)
        elif at_length and not pays.get(said, 0) > 0:
            wrong.append(f"{name}: the text pays it for {said}, the paytable has no pay for {said}")
        elif not at_length and (lowest := min(n for n, pay in pays.items() if pay > 0)) != said:
            wrong.append(f"{name}: the text says from {said}, the paytable pays from {lowest}")
    if wrong:
        return Result("fail", "; ".join(sorted(set(wrong))), slot.lang_root)
    if unread:
        return Result("not_run", f"no paytable row found for {', '.join(sorted(set(unread)))}", slot.lang_root)
    if unparsed:
        return Result("not_run", f"a sentence about pays was not read: {unparsed[0][:120]}", slot.lang_root)
    return Result("pass", f"{len(lows) + len(lengths)} claim(s) agree with the paytable", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
