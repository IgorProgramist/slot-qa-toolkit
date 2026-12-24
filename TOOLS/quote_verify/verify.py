"""Code check of what a model extracted from the rules text: the quote is there and it holds the value (D-015)."""

import re
import unicodedata
from dataclasses import dataclass

from common.verdicts import Finding, Verdict

MIN_QUOTE = 8
# NFKC already turns the ellipsis into "..." and the no-break space into a space; it leaves these alone.
_TYPOGRAPHY = str.maketrans({**dict.fromkeys("“”„«»", '"'), **dict.fromkeys("‘’‚", "'"), **dict.fromkeys("‐‑–—−", "-"), **dict.fromkeys("×✕", "x")})
_COMMA_DECIMAL = {"de", "uk", "fi", "pt", "es", "tr", "ru"}
_TOKEN = re.compile(r"(\d+(?:(?:[.,]| (?=\d{3}(?!\d)))\d+)*)(\s?%)?")


@dataclass(frozen=True)
class ExtractedFact:
    field: str
    value: str | float
    quote: str
    locale: str = "en"


def normalise(text: str) -> str:
    """The same text for a quote and its source: typography, whitespace and case do not count."""
    text = unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY)
    return " ".join(text.split()).casefold()


def normalise_number(text: str, locale: str | None = None) -> float | None:
    """A number as written in `locale`; without a locale only unambiguous input is read."""
    digits = re.sub(r"(?<=\d) (?=\d)", "", normalise(text)).removesuffix("x").strip()
    if locale is None:
        separators = re.findall(r"[.,]", digits)
        if len(set(separators)) == 1 and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", digits):
            return None  # "5,000" is five thousand in one language and five in another
        locale = "de" if separators and separators[-1] == "," else "en"
    group, decimal = (".", ",") if locale in _COMMA_DECIMAL else (",", ".")
    pattern = rf"(?:\d{{1,3}}(?:{re.escape(group)}\d{{3}})+|\d+)(?:{re.escape(decimal)}\d+)?"
    if not re.fullmatch(pattern, digits):
        return None
    return float(digits.replace(group, "").replace(decimal, "."))


@dataclass(frozen=True)
class _Number:
    forms: tuple[float, ...]  # "96%" is 96 and 0.96
    start: int
    end: int

    def is_(self, value: float) -> bool:
        return any(abs(form - value) < 1e-9 for form in self.forms)


def _numbers_in(quote: str, locale: str) -> list[_Number]:
    numbers = []
    for found in _TOKEN.finditer(quote):
        number = normalise_number(found[1], locale)
        if number is not None:
            forms = (number, number / 100) if found[2] else (number,)
            numbers.append(_Number(forms, found.start(), found.end()))
    return numbers


# Which number belongs to which field. A field name not listed here has no rule: the number only has to be there.
_COUNTED = re.compile(r"(?:free_spins|retrigger|paytable\.\w+)\.(\d+)$")
_WORDS = dict(zip(range(1, 11), ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")))
_LIST_GAP = re.compile(r"\s*(?:/|,|or|and|, or|, and)\s*\+?\s*")
_TIMES = r"\s*(?:x(?![a-z])|times\b)"
_UNIT_AFTER = {"lines": r"\s+(?:\w+\s+){0,2}(?:pay)?lines?\b", "ways": r"\s+(?:\w+\s+){0,2}ways\b", "max_multiplier": _TIMES}
# A limit belongs to the last limit word written before the number: "maximum bet is 100 and minimum bet is 0.10".
_TOPIC = re.compile(
    r"\b(?:(?P<min>min\w*)|(?P<maxbet>max\w*(?=\s+(?:bet|stake)))|(?P<step>step\w*)|(?P<default>default\w*)|(?P<rtp>return|rtp)|(?P<win>win\w*|cap\w*))"
)
_TOPIC_OF = {
    "rtp": "rtp", "max_win": "win", "max_multiplier": "win", "bet_limits.min": "min", "bet_limits.max": "maxbet",
    "bet_limits.step": "step", "bet_limits.default": "default",
}


def _lists(quote: str, numbers: list[_Number]) -> list[list[_Number]]:
    """Numbers written as one list ("3 or 4", "+3 / +5 / +8") stay together."""
    lists: list[list[_Number]] = []
    for number in numbers:
        if lists and _LIST_GAP.fullmatch(quote[lists[-1][-1].end : number.start]):
            lists[-1].append(number)
        else:
            lists.append([number])
    return lists


def _topic_before(quote: str, end: int) -> str | None:
    found = None
    for match in _TOPIC.finditer(quote, 0, end):
        found = match.lastgroup
    return found


def _counted(quote: str, numbers: list[_Number], count: int, value: float) -> bool:
    """The value stands at the same place in the list that follows the list holding the count."""
    word = _WORDS.get(count)
    if word:
        numbers = sorted(
            numbers + [_Number((float(count),), w.start(), w.end()) for w in re.finditer(rf"\b{word}\b", quote)],
            key=lambda n: n.start,
        )
    lists = _lists(quote, numbers)
    return any(
        key.is_(count) and len(after) == len(before) and after[index].is_(value)
        for before, after in zip(lists, lists[1:])
        for index, key in enumerate(before)
    )


def _bound(quote: str, numbers: list[_Number], field: str, value: float) -> bool:
    counted = _COUNTED.match(field)
    if counted:
        return _counted(quote, numbers, int(counted[1]), value)
    if field.startswith("buy."):
        prices = [n for n in numbers if re.match(_TIMES, quote[n.end :])]
        return len(prices) == 1 and prices[0].is_(value)
    fitting = [n for n in numbers if n.is_(value)]
    topic = _TOPIC_OF.get(field)
    if topic:
        fitting = [n for n in fitting if _topic_before(quote, n.start) == topic]
    if field == "rtp":
        fitting = [n for n in fitting if len(n.forms) == 2]  # written as a percent
    if field == "max_win":
        fitting = [n for n in fitting if not re.match(_TIMES, quote[n.end :])]  # money, not "times the bet"
    unit = _UNIT_AFTER.get(field)
    return any(unit is None or re.match(unit, quote[n.end :]) for n in fitting)


def _value_problem(quote: str, fact: ExtractedFact) -> str:
    value, missing = fact.value, "the value is not in its quote"
    number = float(value) if isinstance(value, (int, float)) else normalise_number(value, fact.locale)
    if number is None:
        found = re.search(rf"(?<!\w){re.escape(normalise(str(value)))}(?!\w)", quote)
        return "" if found else missing
    numbers = _numbers_in(quote, fact.locale)
    if not any(n.is_(number) for n in numbers):
        return missing
    return "" if _bound(quote, numbers, fact.field, number) else f"the number is in the quote but not bound to {fact.field}"


def _stands_whole(quote: str, source: str) -> bool:
    """The quote is in the text and at least once neither of its ends cuts a number: "500" is not in "5000"."""
    numbers = []
    for found in re.finditer(r"\d+(?:[.,]\d+)*", source):
        listed = re.fullmatch(r"\d+(?:,\d{1,2}){2,}", found[0])  # "1,2,3" is three numbers, "1,20" is one
        parts = [part.span() for part in re.finditer(r"\d+", found[0])] if listed else [(0, len(found[0]))]
        numbers += [(found.start() + a, found.start() + b) for a, b in parts]
    return any(not any(a < cut < b for a, b in numbers for cut in (at.start(), at.start() + len(quote)))
               for at in re.finditer(f"(?={re.escape(quote)})", source))


def _rejection(source: str, fact: ExtractedFact) -> str:
    quote = normalise(fact.quote)
    if isinstance(fact.value, bool):
        return "a boolean is not a value"
    if len(quote) < MIN_QUOTE:
        return f"the quote is shorter than {MIN_QUOTE} characters"
    if quote.endswith("..."):
        return "the quote is cut with an ellipsis"
    if not _stands_whole(quote, source):
        return "the quote is not in the text"
    return _value_problem(quote, fact)


def verify_quotes(source: str, facts: list[ExtractedFact]) -> list[Finding]:
    """`match` for a fact whose quote and value hold, `mismatch` with the reason for any other."""
    text = normalise(source)
    findings = []
    for fact in facts:
        reason = _rejection(text, fact)
        verdict = Verdict.MISMATCH if reason else Verdict.MATCH
        findings.append(Finding(fact.field, verdict, str(fact.value), fact.quote, "rules text", reason))
    return findings
