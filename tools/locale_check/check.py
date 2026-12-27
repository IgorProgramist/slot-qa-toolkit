"""A translation file of a slot against its English one: keys, numbers, placeholders, leftovers, spacing.

    py -3.14 -I tools/locale_check/check.py <lang_en.json> <lang_xx.json> <findings.csv>

The findings are places to read, not verdicts: a person confirms each before it becomes a bug.
"""

import csv
import json
import re
import sys
from collections import Counter
from dataclasses import astuple, dataclass
from pathlib import Path

PLACEHOLDER = re.compile(r"\{[^{}]*\}")
# One number with its group separators ("1,000", "1 000", "0.5"), as the digits it means.
NUMBER = re.compile(r"\d+(?:[.,  ]\d{3})*(?:[.,]\d+)?")
# The number with the unit that changes its meaning, as a sign or as a word: "96 %", "96 відсотків", "5000x", "5 разів".
# A cross before another operand ("4 × (2 + 5)") is multiplication, not a unit.
_PERCENT = r"%|відсотк\w*|процент\w*|por ciento|percent(?![^\W\d_])"
_TIMES = r"[x×х](?![^\W\d_])(?!\s*[\d({$])|(?:times|раз(?:а|и|ів)?|veces|vezes)(?![^\W\d_])"
WITH_UNIT = re.compile(rf"({NUMBER.pattern})(?:\s?({_PERCENT})|\s?({_TIMES}))?")
TWICE = re.compile(r"\b(вдвое|вдвоє|вдвічі|удвоє|удвічі|удвое)\b", re.IGNORECASE)  # "2×" said in a word
RUSSIAN = re.compile(r"[ыэъёЫЭЪЁ]")
SENTENCE = re.compile(r"[.!?։](?=\s|$)")  # ։ is the Armenian full stop
# A rule that forbids something must still forbid it: the words of each language that can carry that.
NEGATION_EN = re.compile(r"\b(not|no|never|cannot|unavailable|only|without)\b", re.IGNORECASE)
NEGATION = {
    "es": r"\b(no|ni|nunca|sin|solo|sólo|únicamente|tampoco|ningún|ninguna|indisponible)\b",
    "pt": r"\b(não|nem|nunca|sem|só|apenas|somente|nenhum|nenhuma|indisponível)\b",
    "uk": r"\b(не|ні|нема|немає|без|лише|тільки|жоден|жодна|жодних|недоступн\w*)\b",
    "ru": r"\b(не|нет|ни|без|только|лишь|никакой|никаких|недоступн\w*)\b",
    "he": r"(לא|אין|אינ|רק|בלי|ללא)",
    "ka": r"(არ|ვერ|მხოლოდ|გარეშე)",
    "hy": r"(չ|ոչ|միայն|առանց)",
}


@dataclass(frozen=True)
class Issue:
    key: str
    kind: str
    english: str
    translated: str


def _numbers(text: str) -> Counter:
    found = WITH_UNIT.findall(PLACEHOLDER.sub(" ", text))
    return Counter(re.sub(r"[  ]|(?<=\d)[.,](?=\d{3}(?!\d))", "", n).replace(",", ".") + ("%" if percent else "x" if times else "")
                   for n, percent, times in found)


def _changed(source: Counter, translated: Counter) -> bool:
    """Numbers differ, and not only by small whole numbers without a unit that are gone.

    Such a number is taken to have become a word ("reel 3" as "the third reel"); a dropped one is not told apart."""
    lost, added = source - translated, translated - source
    return bool(added) or not all(n.isdigit() and int(n) <= 10 for n in lost)


def _left_in_english(english: str, translated: str) -> bool:
    """Same words as the English sentence: names written in capitals (a brand, a feature) are allowed."""
    words = re.findall(r"[A-Za-z]{2,}", PLACEHOLDER.sub(" ", english))
    return english == translated and len(words) >= 2 and not all(w.isupper() for w in words)


def check_locale(english: dict[str, str], translated: dict[str, str], language: str) -> list[Issue]:
    found = [Issue(k, "missing", english[k], "") for k in english if k not in translated]
    found += [Issue(k, "extra", "", str(translated[k])) for k in translated if k not in english]
    for key in english.keys() & translated.keys():
        source, text = str(english[key]), str(translated[key])
        kinds = []
        if not text.strip():
            kinds.append("empty")
        else:
            # The same names, not the same count: a language may say {symbol} where English says "it".
            if set(PLACEHOLDER.findall(source)) != set(PLACEHOLDER.findall(text)):
                kinds.append("placeholders")
            if _changed(_numbers(source) - Counter({"2x": len(TWICE.findall(text))}), _numbers(text)):
                kinds.append("numbers")
            if _left_in_english(source, text):
                kinds.append("untranslated")
            if language == "uk" and RUSSIAN.search(text):
                kinds.append("russian letters")
            if "  " in text or text != text.strip() and source == source.strip():
                kinds.append("spacing")
            if len(SENTENCE.findall(text)) < len(SENTENCE.findall(source)):
                kinds.append("fewer sentences")
            words = NEGATION.get(language)
            if words and NEGATION_EN.search(source) and not re.search(words, text, re.IGNORECASE):
                kinds.append("no negation")
        found += [Issue(key, kind, source, text) for kind in kinds]
    return sorted(found, key=lambda i: (i.kind, i.key))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    name = Path(args[1]).stem.split("_") if len(args) == 3 else []
    if len(name) < 2 or name[0] != "lang":
        print("usage: check.py <lang_en.json> <lang_xx.json> <findings.csv>", file=sys.stderr)
        return 2
    english, translated = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args[:2])
    language = name[1]
    issues = check_locale(english, translated, language)
    out = Path(args[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["key", "kind", "english", "translated"])
        writer.writerows(astuple(i) for i in issues)
    print(f"{language}: {len(english)} keys, findings {dict(Counter(i.kind for i in issues))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
