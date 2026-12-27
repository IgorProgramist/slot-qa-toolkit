"""The release checklist points a tool can judge, for all 12 slots, from the recorded rounds and the filed bugs.

    py -3.14 -I -X utf8 tools/qa_tools/checklist12.py [<out.md>]     # also <out>.html with GO / NO-GO per slot

A cell passes only when a round matched; "—" means the recordings hold nothing to judge it by, and says why.
A bug names the screen rows it fails in its `checklist` field of report_content.json.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
BASE = TOOLS.parent
sys.path[:0] = [str(TOOLS), str(TOOLS / "report_build")]

from slot_inventory.inventory import read_initial_data  # noqa: E402
from common.shell import markdown, shell  # noqa: E402
from run_slice import analyse  # noqa: E402

REPORTS = BASE / "testdata/deployment/report/reports"
EVIDENCE = BASE / "testdata/deployment/report/evidence"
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
# Checks of the screen: a slot named by a bug of the row fails; another passes only if the screen matrix measured it.
SCREEN_ROWS = [
    ("REL-10.2", "Телефон боком: гру видно та можна запустити"),
    ("REL-10.1", "Кнопки не накривають одна одну на всіх формах екрана"),
]
# Why a cell of these checks is empty; any other empty cell has no such round in the recordings.
NO_DATA = {("slot_joker_777", "WIN"): "у конфігу нема пейтейблу"}


def newest_matrix(root: Path) -> Path:
    """The screen measurements of the latest day; a folder name ends in its date."""
    return max(root.glob("ui_matrix_*"), key=lambda path: path.name, default=root / "ui_matrix_none")


def cell(counts: Counter, rules: list[str], known: dict[str, str], *reasons: str) -> str:
    failed = [rule for rule in rules if counts[rule, "mismatch"]]
    if failed:
        return f"fail ({known.get(failed[0], 'бага ще нема')})"
    if all(counts[rule, "match"] for rule in rules):
        return "pass"
    return f"— ({'; '.join(reasons) or 'у записах нема такого раунду'})"


def has_hits(matrix: Path, slot: str) -> bool:
    """Both screens have a hit table with something in it: a run that died leaves an empty file."""
    tables = [matrix / f"{slot}_{on}" / "hits.csv" for on in ("phone", "desktop")]
    return all(table.is_file() and table.stat().st_size > 0 for table in tables)


def _counts(slot: str, unread: list[str]) -> Counter:
    counts: Counter = Counter()
    for frames in sorted((EVIDENCE / slot).glob("*/frames.jsonl")):
        try:
            findings, _, _ = analyse(frames)
        except Exception as error:  # a cut or empty recording judges nothing, and the page says which
            unread.append(unread_line(f"{slot}/{frames.parent.name}", error))
            continue
        for finding in findings:
            counts[finding.id.split()[0], finding.verdict.value] += 1
    return counts


def unread_line(where: str, error: Exception) -> str:
    """A recording that cannot be judged, in words: the reader is not shown the error of a program."""
    return f"{where}: не прочитано, запис порожній або обірваний, за ним нічого не судили"


def build(content: dict | None = None) -> str:
    content = content or json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))
    matrix = newest_matrix(BASE / "testdata/testing")
    slots = sorted(path.name for path in EVIDENCE.iterdir() if path.is_dir())
    unread: list[str] = []
    counts = {slot: _counts(slot, unread) for slot in slots}
    lines = ["# Релізний чекліст: усі 12 слотів, пункти, які судить інструмент", "",
             "У рядках про раунди `pass` стоїть тільки там, де записаний раунд зійшовся за кожним правилом рядка.",
             "У рядках REL-10 `pass` означає: екран слота виміряний на всіх формах і баг цього пункту на ньому не заведений.",
             "«—» означає, що перевірити нема з чим.",
             "Повний чекліст із ручними пунктами для трьох слотів: `release_checklist_uk.md`.", "",
             "| Перевірка | " + " | ".join(slot.removeprefix("slot_") for slot in slots) + " |",
             "|---" * (len(slots) + 1) + "|"]
    for row_id, name, rules in ROWS:
        cells = []
        for s in slots:
            known = {rule: bug for (slot, rule), bug in KNOWN.items() if slot == s}
            why = [NO_DATA[s, rule] for rule in rules if (s, rule) in NO_DATA]
            cells.append(cell(counts[s], rules, known, *why))
        lines.append(f"| {row_id} {name} | " + " | ".join(cells) + " |")
    for row_id, name in SCREEN_ROWS:
        cells = []
        for slot in slots:
            hit = sorted(bug["id"] for bug in content["bugs"]
                         if row_id in bug.get("checklist", ()) and slot in (bug.get("slots") or ()))
            measured = "pass" if has_hits(matrix, slot) else "— (екран не виміряний)"
            cells.append(f"fail ({', '.join(hit)})" if hit else measured)
        lines.append(f"| {row_id} {name} | " + " | ".join(cells) + " |")
    if unread:
        lines += ["", f"Записів не прочитано: {len(unread)}.", "", *[f"- {line}" for line in unread]]
    return "\n".join(lines) + "\n"


def verdicts(content: dict, slots: list[str]) -> dict[str, tuple[str, list[str]]]:
    """NO-GO while a High bug names the slot; anything lower is the team's call."""
    found = {}
    for slot in slots:
        high = sorted(bug["id"] for bug in content["bugs"]
                      if bug["severity"].startswith("High") and slot in (bug.get("slots") or ()))
        found[slot] = ("NO-GO" if high else "GO", high)
    return found


def version(math: dict) -> str:
    """The game version, with its build when the server sends one."""
    return f"{math.get('version')}" + (f" build {math['build']}" if math.get("build") is not None else "")


def builds(slots: list[str]) -> dict[str, tuple[str, str]]:
    """The game version and the day of the newest recording of each slot."""
    found = {}
    for slot in slots:
        for frames in sorted((EVIDENCE / slot).glob("*/frames.jsonl")):  # folders start with their date
            if frames.stat().st_size and (data := read_initial_data(frames)):
                math = data.get("game", {}).get("math", {})
                found[slot] = (version(math), frames.parent.name[:10])
    return found


def page(table: str, content: dict, known: dict[str, tuple[str, str]]) -> str:
    """The table of the checklist under the release call."""
    head = next(line for line in table.splitlines() if line.startswith("|"))
    slots = [f"slot_{cell.strip()}" for cell in head.strip("|").split("|")[1:]]
    called = verdicts(content, slots)
    body_rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines() if line.startswith("|")]
    cells, held = [], []
    for column, (slot, (call, high)) in enumerate(called.items(), start=1):
        unfiled = any(len(row) > column and "бага ще нема" in row[column] for row in body_rows)
        if call == "GO" and (slot not in known or unfiled):  # nothing to judge by, or a failure nobody has looked at
            call = "HOLD"
            held.append(f"{slot.removeprefix('slot_')} ({'розбіжність без бага' if unfiled else 'нема запису'})")
        cells.append(f"{call} ({', '.join(high)})" if high else call)
    rows = ["| Слот | GO / NO-GO | Версія гри | Дата запису |", "|---|---|---|---|"]  # a slot per line fits any screen
    for slot, call in zip(slots, cells):
        built, day = known.get(slot, ("нема запису", "нема запису"))
        rows.append(f"| {slot.removeprefix('slot_')} | {call} | {built} | {day} |")
    intro = ("## Рішення про реліз\n\nВердикти стосуються публічного демо, не stage компанії. Відкритий High на слоті означає NO-GO. Нижчі баги видно в таблиці, рішення по них "
             "за командою. Кроки та докази кожного бага: [звіт](ATATA_QA_report_uk.html#bugs).\n\n"
             + (f"HOLD: рішення не прийняте, бо нема чого судити: {', '.join(held)}.\n\n" if held else "") + "\n".join(rows))
    body = markdown(intro + "\n\n" + table.split("\n", 1)[1]).replace(
        "<code>release_checklist_uk.md</code>",
        '<a href="../testdata/deployment/report/reports/release_checklist_uk.md">release_checklist_uk.md</a>')
    style = "<style>@page{size: A4 landscape}@media print{body{font-size:9px}td,th{padding:2px}}</style>"
    return shell("Релізний чекліст: 12 слотів", style + f'<div style="overflow-x:auto">{body}</div>', back="../START_HERE.html")


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else OUT
    content = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))
    table = build(content)
    out.write_text(table, encoding="utf-8")
    slots = sorted(path.name for path in EVIDENCE.iterdir() if path.is_dir())
    out.with_suffix(".html").write_text(page(table, content, builds(slots)), encoding="utf-8", newline="\n")
    print(out.as_posix())
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
