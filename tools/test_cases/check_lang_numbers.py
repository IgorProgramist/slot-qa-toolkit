"""Every number of an English text is also in each translation of the same key (separators differ by language).

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import OFFERED, Result, Slot, run_one  # noqa: E402

BUG = "generic"

SPELLED = 10  # "reel 1", "3-of-a-kind": a translation may write such a number as a word

# The words that may stand for 1..10, by their beginnings; a language without a list may drop no number.
WORDS = {
    "en": ("one|first|single", "two|second|twice|pair|both", "three|third|triple", "four", "five|fifth",
           "six", "seven", "eight", "nine", "ten|tenth"),
    "es": ("un[oa]?|prim", "dos|segund|doble|pareja", "tres|tercer|tr[íi]o", "cuatro|cuart", "cinco|quint",
           "seis|sext", "siete|s[ée]ptim", "ocho|octav", "nueve|noven", "diez|d[ée]cim"),
    "pt": ("um|uma|primeir", "dois|duas|segund|dupl|dobr|par", "tr[êe]s|terceir|trinca|trio", "quatro|quart",
           "cinco|quint", "seis|sext", "sete|s[ée]tim", "oito|oitav", "nove|non[oa]", "dez|d[ée]cim"),
    "uk": ("перш|один|одн", "друг|дві|двох|двічі|вдвічі|пар|два", "тре[тч]|три|трьох|трі", "четвер|чотир", "п.ят",
           "шіст|шост", "сім|сьом", "вісім|восьм", "дев.ят", "десят"),
    "ru": ("перв|один|одн", "втор|два|две|двух|вдвое|пар", "трет|три|тр[её]х|тройк", "четверт|четыр|четвёрт",
           "пят", "шест", "сем|седьм", "восем|восьм", "девят", "десят"),
}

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


def counted(text: object) -> Counter:
    """Every number of a text with the times it stands there."""
    return Counter(n for match in NUMBER.finditer(MARKUP.sub(" ", str(text))) for n in numbers(match[0]))


def _said(value: str, language: str, text: str) -> int:
    """How many words of a language stand for the small number in the text."""
    words = WORDS.get(language)
    if not words or not 1 <= int(value) <= SPELLED:
        return 0
    return len(re.findall(rf"(?<![^\W\d_])(?:{words[int(value) - 1]})", text, re.IGNORECASE))


def _lost(english: object, translated: str, language: str) -> tuple[list[str], int]:
    """(numbers the translation does not carry, numbers it carries as words). A small number is counted: each place
    it left needs a word. A larger one may be said once for two places ("50/50" as "50 %")."""
    have, want = counted(translated), counted(english)
    lost, words = [], 0
    for value, times in (want - have).items():
        if value.isdigit() and int(value) <= SPELLED:
            # The word must be extra: one the English sentence already says stands for itself.
            if _said(value, language, translated) - _said(value, "en", str(english)) >= 1:
                words += times
            else:
                lost.append(value)
        elif value not in have:
            lost.append(value)
    return sorted(lost), words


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
            lost, spelled = _lost(english[key], str(texts[key]), code)
            words += bool(spelled)
            if lost:
                wrong.append(f"{code}:{key} lacks {', '.join(lost)}")
    if wrong:
        return Result("fail", f"{len(wrong)} of {compared} texts differ: {'; '.join(wrong[:3])}", slot.lang_root)
    if not compared:
        return Result("not_run", "no translation holds a text with numbers")
    said = f"; {words} of them write a small number as a word (not judged)" if words else ""
    return Result("pass", f"the numbers of {compared} translated texts match{said}", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
