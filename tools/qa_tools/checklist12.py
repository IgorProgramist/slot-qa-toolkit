"""The release checklist points a tool can judge, for all 12 slots, from the recorded rounds and the filed bugs.

    py -3.14 -I -X utf8 tools/qa_tools/checklist12.py [<out.md>]     # also <out>.html with GO / NO-GO per slot

A cell passes only when a round matched; "—" means the recordings hold nothing to judge it by, and says why.
A bug names the screen rows it fails in its `checklist` field of report_content.json.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from html import escape
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
BASE = TOOLS.parent
sys.path[:0] = [str(TOOLS), str(TOOLS / "report_build")]

from slot_inventory.inventory import read_initial_data  # noqa: E402
from common.shell import SCREEN_THEME, markdown, shell  # noqa: E402
from test_cases.page import SCRIPT as CASE_SCRIPT, STYLE as CASE_STYLE, fact_uk  # noqa: E402
from run_slice import analyse  # noqa: E402

REPORTS = BASE / "tools/testdata/deployment/report/reports"
EVIDENCE = BASE / "tools/testdata/deployment/report/evidence"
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
    matrix = newest_matrix(BASE / "tools/testdata/testing")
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
             "за командою. Кроки та докази кожного бага: [звіт](ATATA_QA_report.html#bugs).\n\n"
             + (f"HOLD: рішення не прийняте, бо нема чого судити: {', '.join(held)}.\n\n" if held else "") + "\n".join(rows))
    body = markdown(intro + "\n\n" + table.split("\n", 1)[1]).replace(
        "<code>release_checklist_uk.md</code>",
        '<a href="../tools/testdata/deployment/report/reports/release_checklist_uk.md">release_checklist_uk.md</a>')
    style = "<style>@page{size: A4 landscape}@media print{body{font-size:9px}td,th{padding:2px}}</style>"
    return shell("Релізний чекліст: 12 слотів", style + f'<div style="overflow-x:auto">{body}</div>', back="../START_HERE.html")


# CHECKLISTS.html: what not to forget, in general and per slot with what was observed there.
CHECKLISTS = REPORTS / "CHECKLISTS.html"
TABLES = BASE / "tools/testdata/testing/test_cases"
# topic -> {check of results.csv / screen_verdicts.csv (a screen case: the first part of its key): the line of the list}
TOPICS = {
    "Старт і файли": {"check_files_missing": "Усі файли гри віддаються сервером", "sound_window": "Вікно звуку видно цілком на кожному екрані",
                      "phone_turn": "Після повороту телефона гра лишається на екрані", "rotate_window": "Вікно «Rotate your device» нічим не накрите"},
    "Ставка": {"check_bet_limits": "Ставки в межах конфігу в записаних раундах", "bet_limits": "«−» та «+» доходять до меж конфігу",
               "bet_ladder": "Стартова ставка кожної валюти є в списку ставок"},
    "Спін і гроші": {"check_balance_chain": "Баланс: списання та зарахування без дублів", "check_balance_display": "На екрані той самий баланс, що на сервері",
                     "check_round_rules": "Правила раунду в записах", "check_missed_wins": "Жоден виграш з поля не пропущений",
                     "balance": "Подвійний клік, пробіл та Enter не роблять другої ставки", "money_format": "Один формат грошей на всьому екрані"},
    "Виграші та правила": {"check_paytable_text": "Тексти правил не суперечать пейтейблу", "check_rtp": "RTP однаковий у всіх місцях",
                           "check_wild_multiplier": "Множник Wild у фріспінах", "rules_example": "Приклади виплат у правилах правильні",
                           "big_win_tier": "Великі виграші показані так, як пишуть правила", "check_chance_numbers": "Шанс бонусу в текстах",
                           "chance_button": "Число на кнопці збігається з правилами"},
    "Бонус і купівля": {"check_bonus_pair": "Бонус закінчується", "check_holdwin": "Лічильник респінів Hold&Win", "free_bets": "Фрібети не чіпають баланс"},
    "Подвоєння": {"check_gamble_offer": "Подвоєння пропонується там, де обіцяють правила", "check_gamble_text": "Заборона подвоєння є в усіх мовах",
                  "gamble": "Баланс після подвоєння"},
    "Автогра й турбо": {"autoplay": "Autoplay грає та зупиняється", "turbo": "Turbo не міняє гроші"},
    "Звук": {"sound": "Вибір звуку після перезавантаження"},
    "Мови": {"lang_text": "Текст правил без помилок", "untranslated_words": "Нема неперекладених слів", "missing_keys_on_screen": "На екрані нема пропущених ключів",
             "check_grammar_known": "Відомі помилки перекладу", "check_lang_files": "Є файл кожної запропонованої мови",
             "check_lang_keys": "У перекладах усі ключі", "check_lang_numbers": "Числа в перекладах ті самі"},
    "Екран": {"layout": "Зміна вікна під час спіну", "layout_overlap": "Елементи не накривають один одного",
              "sideways_controls": "Боком з панелями браузера кнопки видно", "tap_zone": "Дотик іде в ту кнопку, по якій натиснув"},
    "Зв’язок": {"reconnect": "Раунд переживає обрив зв’язку"},
    "Історія": {"history": "Кожен раунд є в історії зі ставкою та виграшем"},
}
WITHDRAWN = {"BUG-24": "drop", "BUG-27": "питання команді"}  # F08: not bugs; the first is correct behaviour, the second a question
WORDS = {"pass": "пройшло", "fail": "не пройшло", "none": "не перевірено", "skip": "не стосується"}
NOTE = "Чекліст каже, що не забути перевірити. Тест-кейс дає кроки та очікуваний результат: вони на сторінці тест-кейсів."


TAB_NAMES = {"slot_milk": "Milk Runners", "slot_santas_jugs": "3 Santa's Jugs", "slot_joker_coin2": "Joker Coin Extra Row",
             "slot_glifo": "GLIFO.EXE Ways", "slot_glifo_lighthouse": "GLIFO.EXE Lighthouse"}


def slot_names() -> list[str]:
    return [s["slug"] for s in json.loads((TOOLS / "ws_capture" / "slots.public.json").read_text(encoding="utf-8"))["slots"]]


def _observed() -> dict[tuple[str, str], list[dict]]:
    found: dict[tuple[str, str], list[dict]] = {}
    for name, proof in (("results.csv", "evidence"), ("screen_verdicts.csv", "picture")):
        with (TABLES / name).open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                key = row["case_key"].split("|")[0] if row["check"] == "ui_cases" else row["check"]
                found.setdefault((row["slot"], key), []).append(row | {"proof": row[proof]})
    return found


def _line(text: str, rows: list[dict], filed: set[str], cards: dict) -> tuple[str, str] | None:
    """One line of a slot: (kind, its table row). None for a line that only a withdrawn bug spoke about."""
    named = lambda row: [bug.strip() for bug in row["bug"].split(",") if bug.strip().startswith("BUG-")]
    rows = [row for row in rows if not (named(row) and all(WITHDRAWN.get(b) == "drop" and b not in filed for b in named(row)))]
    failed = [row for row in rows if row["status"] == "fail"]
    passed = [row for row in rows if row["status"] == "pass"]
    skipped = [row for row in rows if row["status"] == "not_applicable"]
    kind, deciding = next(((k, r[0]) for k, r in (("fail", failed), ("pass", passed), ("skip", skipped)) if r), ("none", None))
    fact, proof, bug_cell = "", "", ""
    if deciding:
        fact = escape(fact_uk(deciding["fact"]))
        proof = f"<code>{escape('/'.join(deciding['proof'].split('/')[-3:]))}</code>" if deciding["proof"] else ""
    if kind == "fail":
        ids = sorted({bug for row in failed for bug in named(row)})
        links = [f'<a href="{escape(cards[b])}">{b}</a>' if b in cards else b for b in ids if b in filed]
        links += [WITHDRAWN[b] for b in ids if b not in filed and b in WITHDRAWN]
        bug_cell = ", ".join(links) or "бага не заведено: на екрані не перевірялось"
    return kind, f'<tr class="{kind}"><td>{escape(text)}</td><td class="st">{WORDS[kind]}</td><td>{fact}</td><td>{proof}</td><td>{bug_cell}</td></tr>'


def checklists(content: dict) -> str:
    observed = _observed()
    filed = {bug["id"] for bug in content["bugs"]}
    cards = content.get("short", {}).get("cards", {})
    general = "".join(f"<h3>{topic}</h3><ul>" + "".join(f"<li>{escape(text)}</li>" for text in lines.values()) + "</ul>"
                      for topic, lines in TOPICS.items())
    tabs = ['<button class="tab on" data-tab="general">Загальний</button>']
    panels = [f'<section id="general" class="on">{general}</section>']
    for slot in slot_names():
        title = TAB_NAMES.get(slot, slot.removeprefix("slot_").replace("_", " ").title())
        kinds: Counter = Counter()
        body = []
        for topic, lines in TOPICS.items():
            rows = []
            for key, text in lines.items():
                made = _line(text, observed.get((slot, key), []), filed, cards)
                if made:
                    kinds[made[0]] += 1
                    rows.append(made[1])
            body.append(f'<h3>{topic}</h3><div class="scroll"><table><tr><th>Що перевірити</th><th>Стан</th><th>Що побачив</th>'
                        f'<th>Файл прогону</th><th>Баг</th></tr>{"".join(rows)}</table></div>')
        counted = " · ".join(f"{WORDS[k]}: {kinds[k]}" for k in ("pass", "fail", "none", "skip"))
        tabs.append(f'<button class="tab" data-tab="{slot}">{escape(title)}</button>')
        panels.append(f'<section id="{slot}"><p>{counted}</p>{"".join(body)}</section>')
    style = CASE_STYLE + " tr.none td.st,tr.skip td.st{color:#666} header a{color:#fff}"
    return ('<!doctype html>\n<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>Чеклісти</title><style>{style}{SCREEN_THEME}</style></head><body>"
            f'<header><h1>Чеклісти: загальний та 12 слотів</h1><p><a href="../START_HERE.html">← На першу сторінку</a> · {NOTE}</p></header>'
            f'<nav>{"".join(tabs)}</nav>{"".join(panels)}<script>{CASE_SCRIPT}</script></body></html>\n')


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else OUT
    content = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))
    table = build(content)
    out.write_text(table, encoding="utf-8")
    slots = sorted(path.name for path in EVIDENCE.iterdir() if path.is_dir())
    out.with_suffix(".html").write_text(page(table, content, builds(slots)), encoding="utf-8", newline="\n")
    print(out.as_posix())
    if not argv:
        CHECKLISTS.write_text(checklists(content), encoding="utf-8", newline="\n")
        print(CHECKLISTS.as_posix())
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
