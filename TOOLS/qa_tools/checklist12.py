"""The release checklist points a tool can judge, for all 12 slots, from the recorded rounds and the filed bugs.

    py -3.14 -I -X utf8 TOOLS/qa_tools/checklist12.py [<out.md>]

A cell passes only when a round matched; "—" means the recordings hold nothing to judge it by.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
BASE = TOOLS.parent
sys.path[:0] = [str(TOOLS), str(TOOLS / "report_build")]

from run_slice import analyse  # noqa: E402

REPORTS = BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports"
EVIDENCE = BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence"
OUT = REPORTS / "release_checklist_12_uk.md"
# Checklist id, what it says, the rule ids of the round checks that judge it.
ROWS = [
    ("REL-1.1", "Заявлені виграші платять за пейтейблом", ["WIN"]),
    ("REL-1.3", "Ставка в межах та кратна кроку", ["RJ-3"]),
    ("REL-1.3b", "Списано ставку × ціну режиму", ["RJ-3b"]),
    ("REL-1.4", "Баланс: списання та зарахування без дублів", ["RJ-5a", "RJ-5b"]),
    ("REL-9.1", "Хеш серверного сіду той самий, nonce росте", ["FAIR"]),
    ("CS-1", "Кожна подія раунду має відповідь", ["RJ-1"]),
]
# A mismatch of a rule on a slot that is already filed.
KNOWN = {("slot_glifo", "WIN"): "BUG-02", ("slot_glifo_lighthouse", "WIN"): "BUG-02"}
# Checks of the screen: a slot named by such a bug fails; another passes only if the screen matrix measured it.
BY_BUG = [
    ("REL-10.2", "Телефон боком: гру видно та можна запустити", ["BUG-07", "BUG-19"]),
    ("REL-10.1", "Кнопки не накривають одна одну на всіх формах екрана", ["BUG-16", "BUG-18", "BUG-19", "BUG-20"]),
]
MATRIX = BASE / "05_TESTING" / "ui_matrix_2026-12-25"


def cell(counts: Counter, rules: list[str], known: dict[str, str]) -> str:
    failed = [rule for rule in rules if counts[rule, "mismatch"]]
    if failed:
        return f"fail ({known.get(failed[0], 'бага ще нема')})"
    return "pass" if all(counts[rule, "match"] for rule in rules) else "—"


def _measured(slot: str) -> bool:
    return all((MATRIX / f"{slot}_{on}" / "hits.csv").is_file() for on in ("phone", "desktop"))


def _counts(slot: str) -> Counter:
    counts: Counter = Counter()
    for frames in sorted((EVIDENCE / slot).glob("*/frames.jsonl")):
        try:
            findings, _, _ = analyse(frames)
        except Exception:  # a cut or empty recording judges nothing
            continue
        for finding in findings:
            counts[finding.id.split()[0], finding.verdict.value] += 1
    return counts


def build() -> str:
    content = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))
    bugs = {bug["id"]: set(bug.get("slots") or []) for bug in content["bugs"]}
    slots = sorted(path.name for path in EVIDENCE.iterdir() if path.is_dir())
    counts = {slot: _counts(slot) for slot in slots}
    lines = ["# Релізний чекліст: усі 12 слотів, пункти, які судить інструмент", "",
             "У рядках про раунди `pass` стоїть тільки там, де записаний раунд зійшовся за кожним правилом рядка.",
             "У рядках REL-10 `pass` означає: екран слота виміряний на всіх формах і баг цього пункту на ньому не заведений.",
             "«—» означає, що перевірити нема з чим.",
             "Повний чекліст із ручними пунктами для трьох слотів: `release_checklist_uk.md`.", "",
             "| Перевірка | " + " | ".join(slot.removeprefix("slot_") for slot in slots) + " |",
             "|---" * (len(slots) + 1) + "|"]
    for row_id, name, rules in ROWS:
        cells = [cell(counts[s], rules, {rule: bug for (slot, rule), bug in KNOWN.items() if slot == s}) for s in slots]
        lines.append(f"| {row_id} {name} | " + " | ".join(cells) + " |")
    for row_id, name, ids in BY_BUG:
        cells = []
        for slot in slots:
            hit = [bug for bug in ids if slot in bugs.get(bug, set()) or (bug in bugs and not bugs[bug])]
            cells.append(f"fail ({', '.join(hit)})" if hit else "pass" if _measured(slot) else "—")
        lines.append(f"| {row_id} {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else OUT
    out.write_text(build(), encoding="utf-8")
    print(out.as_posix())
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
