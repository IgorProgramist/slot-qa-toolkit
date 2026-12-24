"""Rules-text facts against config facts. `expected` is what the text says, `actual` what the game is configured to do."""

import re
from decimal import Decimal

from common.verdicts import Finding, Verdict
from quote_verify.verify import normalise, normalise_number


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    text = str(value).strip()
    if text.endswith("%"):
        number = normalise_number(text[:-1], "en")
        return None if number is None else number / 100
    return normalise_number(text, "en")


def _same(rules: object, config: object, tolerance: float) -> bool:
    left, right = _number(rules), _number(config)
    if left is not None and right is not None:
        return abs(left - right) <= tolerance
    return normalise(str(rules)) == normalise(str(config))


def _numbers(value: object) -> list[str]:
    return re.findall(r"\d+", str(value))


def compare_facts(rules: dict[str, object], config: dict[str, object], tolerance: float = 1e-9) -> list[Finding]:
    findings = []
    for key in sorted(set(rules) | set(config)):
        expected = str(rules[key]) if key in rules else None
        actual = str(config[key]) if key in config else None
        note = ""
        if key not in rules:
            verdict = Verdict.NOT_STATED
        elif key not in config:
            verdict, note = Verdict.NOT_OBSERVED, "in text, absent from config"
        else:
            # A grid is its numbers: "4 reels × 4 rows" is "4x4".
            same = _numbers(rules[key]) == _numbers(config[key]) if key == "grid" else _same(rules[key], config[key], tolerance)
            verdict = Verdict.MATCH if same else Verdict.MISMATCH
            if key == "grid" and not (_numbers(rules[key]) and _numbers(config[key])):
                verdict, note = Verdict.NOT_OBSERVED, "a grid without numbers cannot be compared"
        findings.append(Finding(key, verdict, expected, actual, "rules text vs config", note))
    return findings
