"""The report for the recruiter: one self-contained Ukrainian HTML file and its PDF.

    py -3.14 -I tools/report_build/full.py <content.json> <out.html> [<out.pdf>] [--base <worklog folder>]

The words come from the content file; every number about a slot is counted from its recorded frames. Paths in the
content file are relative to the worklog folder; a capture path may hold `*`, so no run can be left out (runs without
a spin are skipped). A bug that names a `slot` may use {bonuses}, {bonus_bad}, {wins}, {wins_bad}, {overpaid}.
Images are embedded; a missing file stops the build.
"""

import argparse
import base64
import io
import csv
import json
import re
import os
import shutil
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from common.config import parse_initial_state  # noqa: E402
from common.shell import SCREEN_THEME  # noqa: E402
from common.evidence_scan import scan_file  # noqa: E402
from common.frames import read_frames  # noqa: E402
from common.verdicts import Verdict  # noqa: E402
from config_check.facts import check_observed_wins, config_facts  # noqa: E402
from config_check.texts import render, rules_text  # noqa: E402
from frame_decoder.decoder import Exchange, decode_all, pair_acks  # noqa: E402
from rules_check.rules_check import PLACEMENT, run_rules_check  # noqa: E402
from report_build.minimal import COLOURS, LABELS, LIMITS_TEXT, _text  # noqa: E402
from report_build.pdf import build_pdf  # noqa: E402
from round_checker.tamper import tamper  # noqa: E402
from run_slice import analyse  # noqa: E402
from slot_inventory.inventory import other_build_pictures, read_initial_data  # noqa: E402

CSS = """
body{font-family:'Segoe UI',Arial,sans-serif;margin:0 auto;max-width:980px;padding:24px;color:#161616;line-height:1.45}
h1{font-size:28px;margin:0 0 4px}h2{margin-top:28px;border-bottom:3px solid #ff5a1f;padding-bottom:4px}h3{margin-bottom:6px}
table{border-collapse:collapse;width:100%;font-size:12px;margin:8px 0}td,th{border:1px solid #ccc;padding:4px 6px;text-align:left;vertical-align:top;overflow-wrap:break-word}
.board{width:auto}.board td{min-width:52px;text-align:center}.board .hit{background:#ffe0d1;font-weight:700}
img{max-width:100%;border:1px solid #ccc;margin:6px 0}code{background:#f2f2f2;padding:1px 4px;font-size:12px;overflow-wrap:anywhere}
.cards{display:flex;gap:10px;flex-wrap:wrap;break-inside:avoid}.card{border:1px solid #ddd;border-radius:8px;padding:10px 14px;min-width:130px}.card b{display:block;font-size:22px}
.bug{border-left:5px solid #b3261e;padding:2px 14px;margin:14px 0}h2,h3{break-after:avoid}tr,img{break-inside:avoid}
.tiles{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0;break-inside:avoid}
.tile{flex:1 1 220px;border:1px solid #ddd;border-top:6px solid;border-radius:8px;padding:10px 14px;color:#161616;text-decoration:none}
.tile b{display:block;font-size:17px}.tile span{display:block;font-weight:700;margin:4px 0}.tile small{color:#555}
.tile.critical{border-top-color:#b3261e}.tile.warning{border-top-color:#b7791f}.tile.good{border-top-color:#1e7b34}
details{margin:8px 0}summary{cursor:pointer;font-weight:700}.filter{font:inherit;padding:4px 8px;width:100%;box-sizing:border-box}
@media print{details.cases{display:none}}
"""
STATES = {"critical": "✖", "warning": "◐", "good": "✔"}
FILTER = (
    "<script>document.querySelectorAll('input.filter').forEach(function(box){box.addEventListener('input',function(){"
    "var q=box.value.toLowerCase();box.parentNode.querySelectorAll('tbody tr').forEach(function(row){"
    "row.hidden=row.textContent.toLowerCase().indexOf(q)<0;});});});</script>"
)


def _flat(text: str) -> str:
    """A case keeps one step or fact per line; a table cell of the report says them in one line."""
    return text.replace("\n", "; ")


def _cases(rows: list[dict]) -> str:
    """Every case with a search box; on screen only, the PDF keeps the count."""
    body = "".join(
        "<tr>" + "".join(f"<td>{_text(_flat(row.get(key, '')))}</td>" for key in ("id", "feature", "priority", "steps", "expected_exact")) + "</tr>"
        for row in rows
    )
    return (
        f'<details class="cases"><summary>Показати всі тест-кейси ({len(rows)})</summary>'
        '<input class="filter" type="search" placeholder="Пошук: функція, пріоритет, слово з кроків">'
        "<table><thead><tr><th>ID</th><th>Функція</th><th>Пріоритет</th><th>Кроки</th><th>Очікуємо</th></tr></thead>"
        f"<tbody>{body}</tbody></table></details>"
    )


def _samples(ids: list[str], rows: list[dict], source: str) -> str:
    """A few cases that are printed: the full table is on screen only."""
    by_id = {row["id"]: row for row in rows}
    missing = [case for case in ids if case not in by_id]
    if missing:
        raise ValueError(f"no case {', '.join(missing)} in {source}")
    return "<p><b>Приклади тест-кейсів</b></p>" + _table(
        ["ID", "Пріоритет", "Кроки", "Очікуємо"], [[case, *(_flat(by_id[case].get(key, "")) for key in ("priority", "steps", "expected_exact"))] for case in ids])


def _short_severity(severity: str) -> str:
    """"Low (a note, with a comma)" is "Low" in the list at the top."""
    return severity.split(" (")[0]


def _readable(note: str) -> str:
    """The formula of the checker, in the words of the report."""
    note = re.sub(r"\((\d+) ways on the board, wild multipliers summed per way\)",
                  r"(способів на полі: \1, множники Wild додаються в кожному способі)", note)
    return note.replace("paytable ", "виплата ").replace(" x bet ", " × ставка ").replace(" x ", " × ")


def _checklist(path: Path) -> str:
    """The first markdown table of the file, without its emphasis marks."""
    rows: list[list[str]] = []
    legend: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            cells = [cell.strip().replace("**", "").replace("`", "") for cell in line.strip().strip("|").split("|")]
            if not all(set(cell) <= set("-:") for cell in cells):
                rows.append(cells)
        elif rows:
            break
        elif line.strip() and not line.startswith(("#", ">")):
            legend.append(line.strip().replace("**", "").replace("`", ""))
    if not rows:
        raise ValueError(f"no table in {path.name}")
    return "".join(f"<p>{_text(line)}</p>" for line in legend) + _table(rows[0], rows[1:])


def _tile(slot: dict, numbers: dict) -> str:
    state, label = slot.get("badge") or ["warning", "Перевірено частково"]
    return (
        f'<a class="tile {state}" href="#{_text(slot["slug"])}"><b>{_text(numbers["title"])}</b>'
        f"<span>{STATES[state]} {_text(label)}</span>"
        f"<small>раундів: {numbers['rounds']} · збігається: {numbers['match']} · розбіжність: {numbers['mismatch']}</small></a>"
    )


def _list(items: list[str], tag: str = "ul") -> str:
    return f"<{tag}>" + "".join(f"<li>{_text(item)}</li>" for item in items) + f"</{tag}>"


def _table(header: list[str], rows: list[list[object]]) -> str:
    head = "".join(f"<th>{_text(cell)}</th>" for cell in header)
    body = "".join("<tr>" + "".join(f"<td>{_text(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def _image(path: Path) -> str:
    """The picture as a small JPEG: full-size PNGs made a 24 MB report. The evidence file itself is not touched."""
    from PIL import Image

    with Image.open(path) as image:  # FileNotFoundError on purpose
        small = image.convert("RGB")
    small.thumbnail((1600, 1600))
    buffer = io.BytesIO()
    small.save(buffer, "JPEG", quality=80, optimize=True)
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f'<img alt="{_text(path.name)}" src="data:image/jpeg;base64,{data}">'


def _spins(path: Path) -> list[Exchange]:
    return [e for e in pair_acks(decode_all(read_frames(path))) if e.request.event == "spin"]


def _state(spin: Exchange) -> list[dict]:
    if spin.ack is None:
        return []
    return spin.ack.data[0].get("data", {}).get("round", {}).get("state", [])


def _captures(paths: list[str], base: Path) -> list[Path]:
    """The named captures; a pattern takes every run that made a spin, so none can be left out."""
    found: list[Path] = []
    for entry in paths:
        if "*" in entry:
            found += [path for path in sorted(base.glob(entry)) if path.stat().st_size and _spins(path)]  # empty: a failed run
        else:
            found.append(base / entry)
    if not found:
        raise ValueError(f"no capture with a spin in {paths}")
    return found


def _newest(captures: list[Path]) -> Path:
    """By the time of the first frame: folder names sort `live10` before `live2`."""
    return max(captures, key=lambda path: read_frames(path)[0].ts or "")


def expected_header(stats: dict) -> str:
    """Where a bonus was overpaid the column holds one reading of the rule, and says which."""
    return "За правилом (прочитання А)" if stats.get("bonus_bad") else "За правилами"


def _bonus_stats(captures: list[Path]) -> dict[str, object]:
    """Over the spins that hold a free-spin bonus: how many of them, and of their wins, paid above the rules."""
    bonuses = bonus_bad = wins = wins_bad = under = unjudged = 0
    overpaid = Decimal(0)
    for path in captures:
        data = read_initial_data(path)
        for spin in _spins(path):
            if not any(step.get("type") == "freeSpinTrigger" for step in _state(spin)):
                continue
            findings = check_observed_wins([spin], parse_initial_state(data))
            over = [Decimal(f.actual) - Decimal(f.expected) for f in findings
                    if f.verdict is Verdict.MISMATCH and Decimal(f.actual) > Decimal(f.expected)]
            bonuses += 1
            bonus_bad += bool(over)
            wins += len(findings)
            wins_bad += len(over)
            overpaid += sum(over, Decimal(0))
            under += sum(f.verdict is Verdict.MISMATCH and Decimal(f.actual) < Decimal(f.expected) for f in findings)
            unjudged += sum(f.verdict is Verdict.NOT_OBSERVED for f in findings)
    return {"bonuses": bonuses, "bonus_bad": bonus_bad, "wins": wins, "wins_bad": wins_bad, "overpaid": f"{overpaid:.2f}",
            "under": under, "unjudged": unjudged}


def _board(spec: dict, base: Path) -> str:
    """The board of a wrong win, drawn from the captured data (a payout bug has no telling screenshot)."""
    path, seq, step = base / spec["capture"], spec["seq"], spec["step"]
    config = parse_initial_state(read_initial_data(path))
    spin = next((e for e in _spins(path) if e.ack is not None and e.ack.seq == seq), None)
    state = _state(spin) if spin is not None else []
    wrong = []
    if step < len(state) and state[step].get("type") == "winInfo":
        findings = {f.id: f for f in check_observed_wins([spin], config) if f.verdict is Verdict.MISMATCH}
        wrong = [(win, findings.get(f"WIN {win['symbol']}x{win['kind']} seq {seq} step {step}")) for win in state[step]["wins"]]
        wrong = [(win, finding) for win, finding in wrong if finding is not None]
    if not wrong:
        raise ValueError(f"no wrong win at seq {seq} step {step} of {spec['capture']}")
    board = next(s["board"] for s in reversed(state[:step]) if s.get("type") == "reveal")
    reels = [reel[(len(reel) - rows) // 2 :][:rows] for reel, rows in zip(board, config.grid_rows)]
    html = []
    for win, finding in wrong:
        symbol, kind = win["symbol"], win["kind"]
        rows = []
        for row in range(max(map(len, reels))):
            cells = []
            for number, reel in enumerate(reels):
                cell = reel[row]
                name = f"{cell['name']}×{cell['multiplier']}" if cell.get("multiplier", 1) > 1 else cell["name"]
                hit = number < kind and (cell["name"] == symbol or cell.get("wild"))
                cells.append(f'<td class="hit">{_text(name)}</td>' if hit else f"<td>{_text(name)}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        html.append(
            f"<p>Дошка фріспіна (відтворено з даних гри, це не скрін): виграш {_text(symbol)}×{kind}, "
            f"за правилами {_text(finding.expected)} USD, заплачено {_text(finding.actual)} USD.</p>"
            f'<table class="board">{"".join(rows)}</table>'
        )
    return "".join(html)


def _rules(spec: dict, base: Path, data: dict) -> str:
    """The two recorded readings of the rules text (AIX1), checked and counted by rules_check."""
    config = parse_initial_state(data)
    template = rules_text(json.loads((base / spec["lang"]).read_text(encoding="utf-8")))
    findings = run_rules_check(render(template, config), base / spec["A"], base / spec["B"], config_facts(config), template)
    rejected = [f for f in findings if f.id.startswith("quote ")]
    split = [f for f in findings if f.id.startswith("extractions ")]
    alone = [f for f in findings if f.note.startswith("found by ")]
    unnamed = [f for f in findings if f.verdict is Verdict.NOT_STATED]
    others = {*map(id, rejected + split + alone + unnamed)}
    agreed = [f for f in findings if id(f) not in others]
    match = [f for f in agreed if f.verdict is Verdict.MATCH]
    mismatch = [f for f in agreed if f.verdict is Verdict.MISMATCH]
    html = (
        "<p><b>Правила проти конфігу.</b> Одна модель двічі, з різними промптами, читає текст правил, код перевіряє кожну цитату. "
        f"Фактів, які обидва прочитання назвали однаково: {len(agreed)}; з конфігом збігається: {len(match)} "
        f"(з них лише розміщення числа з конфігу: {sum(f.note == PLACEMENT for f in match)}), розбіжність: {len(mismatch)}. "
        f"Відповідей, які код відкинув (нема такої цитати або число не про це поле): {len(rejected)}. Прочитання розійшлись: {len(split)}; назвала тільки одна: "
        f"{len(alone)}; не названо жодною: {len(unnamed)}.</p>"
    )
    if mismatch or split:
        rows = [[f.id, f.expected, f.actual, _readable(f.note)] for f in mismatch + split]
        html += _table(["Факт", "Текст (або модель A)", "Конфіг (або модель B)", "Примітка"], rows)
    return html


def _counts(captures: list[Path]) -> tuple[Counter, list[list[str]], int]:
    """Verdict counts, wrong wins and rounds over the captures of one slot."""
    counts: Counter = Counter()
    wrong, rounds = [], 0
    facts: set[tuple] = set()  # a fact of the config is one check, however many runs hold it
    for path in captures:
        run = path.parent.name if path.name == "frames.jsonl" else path.stem
        findings, _, played = analyse(path)
        rounds += played
        stated = {f: (f.id, f.verdict, f.expected, f.actual) for f in findings if f.id.startswith("SRC ")}
        findings = [f for f in findings if stated.get(f) not in facts]
        facts.update(stated.values())
        counts.update(f.verdict for f in findings)
        wrong += [[run, f.id, f.expected, f.actual, _readable(f.note)] for f in findings if f.verdict is Verdict.MISMATCH]
    return counts, wrong, rounds


def _overview(overview: dict, base: Path) -> str:
    """One row per slot of the public list, counted from its recordings."""
    rows = []
    for slot in json.loads((base / overview["slots"]).read_text(encoding="utf-8"))["slots"]:
        slug = slot["slug"]
        found = [p for p in sorted(base.glob(overview["captures"].format(slot=slug))) if p.stat().st_size]
        captures = [p for p in found if _spins(p)]
        data = read_initial_data(found[-1]) if found else None
        title = (data or {}).get("game", {}).get("title", "")
        if not captures:
            rows.append([slug, title, "ставок не записувався", "", "", "", ""])
            continue
        counts, _, rounds = _counts(captures)
        rows.append([slug, title, len(captures), rounds, counts[Verdict.MATCH], counts[Verdict.MISMATCH], counts[Verdict.NOT_OBSERVED]])
    return "<h2>Усі слоти</h2>" + _table(["Слот", "Назва", "Записів зі ставками", "Раундів", "Збігається", "Розбіжність", "Не спостерігалось"], rows)


def _slot(slot: dict, base: Path) -> tuple[str, dict[str, object]]:
    captures = _captures(slot["captures"], base)
    data = read_initial_data(_newest(captures))  # the newest run: older ones may hide the guest name
    if data is None:
        raise ValueError(f"no initial_state in {slot['captures'][0]}")
    game, player = data.get("game", {}), data.get("player", {})
    math = game.get("math", {})
    counts, wrong, rounds = _counts(captures)
    cards = "".join(
        f'<div class="card">{LABELS[v]}<b style="color:{COLOURS[v]}">{counts[v]}</b></div>' for v in Verdict
    )
    parts = [
        f"<h3 id=\"{_text(slot['slug'])}\">{_text(game.get('title') or slot['slug'])}</h3>",
        _table(["Що отримали від гри", "Значення"], [
            ["Гостьовий користувач", player.get("nickname", "немає даних")],
            ["Баланс на старті", f"{player.get('balance', 'немає даних')} {game.get('currency', '')}"],
            ["Математика", f"{math.get('model', '')}, версія {math.get('version', '')}, збірка {math.get('build', '')}"],
            ["RTP з конфігу", math.get("rtp", "немає даних")],
            ["Записів гри (captures)", len(captures)],
            ["Перевірено раундів", rounds],
        ]),
        f'<div class="cards">{cards}</div>',
    ]
    if slot.get("verdict"):
        parts.insert(1, f"<p><b>Вердикт:</b> {_text(slot['verdict'])}</p>")
    stats = _bonus_stats(captures)
    stats |= {"title": game.get("title") or slot["slug"], "rounds": rounds, "match": counts[Verdict.MATCH], "mismatch": counts[Verdict.MISMATCH]}
    if stats["bonuses"]:
        parts.append(f"<p>Бонусів записано: {stats['bonuses']}, з вищою виплатою: {stats['bonus_bad']}. Виграшів у бонусах: "
                     f"{stats['wins']}, з них вище за правила: {stats['wins_bad']}. Різниця разом: {stats['overpaid']} USD.</p>")
    if wrong:
        parts.append("<p>Розбіжності:</p>" + _table(["Запис", "Перевірка", expected_header(stats), "Заплачено", "Як рахували"], wrong))
    if slot.get("rules"):
        parts.append(_rules(slot["rules"], base, data))
    if slot.get("cases"):
        with (base / slot["cases"]).open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        areas = Counter(row["feature"] for row in rows)
        parts.append(f"<p>Тест-кейсів: {len(rows)} (" + _text(", ".join(f"{k}: {v}" for k, v in sorted(areas.items()))) + ")</p>")
        parts.append(_cases(rows))
        if slot.get("sample_cases"):
            parts.append(_samples(slot["sample_cases"], rows, slot["cases"]))
    if slot.get("notes"):
        parts.append(_list(slot["notes"]))
    return "".join(parts), stats


def _tamper(spec: dict, base: Path) -> str:
    """Errors planted in copies of recordings, and how many the check saw (round_checker/tamper.py)."""
    rows = [[spec.get("names", {}).get(row["what"], row["what"]), row["tried"], row["caught"]]
            for row in tamper(_captures(spec["captures"], base)) if row["tried"]]
    intro = f"<p>{_text(spec['intro'])}</p>" if spec.get("intro") else ""
    return "<h2>Чи ловить перевірка навмисну помилку</h2>" + intro + _table(["Що підмінили в копії запису", "Разів", "Спіймано"], rows)


def _bug(bug: dict, base: Path, stats: dict[str, dict[str, object]]) -> str:
    numbers = stats[bug["slot"]] if bug.get("slot") else {}

    def fill(text: str) -> str:
        for key, value in numbers.items():
            text = text.replace("{" + key + "}", str(value))
        return text

    bug = bug | {key: fill(bug[key]) for key in ("status", "expected", "actual", "seen", "evidence", "open_question") if key in bug} | {"steps": [fill(s) for s in bug["steps"]]}
    link = f'<p><a href="{_text(bug["link"])}">Картка в Trello</a></p>' if bug.get("link") else ""
    return (
        f'<div class="bug" id="{_text(bug["id"])}"><h3>{_text(bug["id"])}. {_text(bug["title"])}</h3>'
        f"<p><b>Серйозність:</b> {_text(bug['severity'])} · <b>Стан:</b> {_text(bug['status'])}</p>"
        + (f"<p><b>Скільки разів бачив:</b> {_text(bug['seen'])}</p>" if bug.get("seen") else "")
        + (f"<p><b>Раунди:</b> {_text(', '.join(bug['round_ids']))}</p>" if bug.get("round_ids") else "")
        + (f"<p><b>Середовище:</b> {_text(bug['environment'])}</p>" if bug.get("environment") else "")
        + "<p><b>Кроки:</b></p>" + _list(bug["steps"], "ol")
        + f"<p><b>Очікували:</b> {_text(bug['expected'])}</p><p><b>Отримали:</b> {_text(bug['actual'])}</p>"
        + (f"<p><b>Припущення щодо виправлення:</b> {_text(bug['fix'])}</p>" if bug.get("fix") else "")
        + (f"<p><b>Як перевірити фікс:</b> {_text(bug['verify_fix'])}</p>" if bug.get("verify_fix") else "")
        + (f"<p><b>Докази:</b> {_text(bug['evidence'])}</p>" if bug.get("evidence") else "")
        + (f"<p><b>Відкрите питання:</b> {_text(bug['open_question'])}</p>" if bug.get("open_question") else "")
        + "".join(_board(spec, base) for spec in bug.get("boards", []))
        + "".join(_image(base / path) for path in bug.get("images", [])) + link + "</div>"
    )


def build_full_report(content: dict, base: Path, out: Path) -> Path:
    base, out = Path(base), Path(out)
    cards = content.get("short", {}).get("cards", {})  # one place for the card addresses: the short report uses it too
    sections = [f"<h1>{_text(content['title'])}</h1>"]
    if content.get("subtitle"):
        sections.append(f"<p>{_text(content['subtitle'])}</p>")
    slots = {slot["slug"]: _slot(slot, base) for slot in content["slots"]}
    stats = {slug: numbers for slug, (_, numbers) in slots.items()}
    if content.get("summary"):
        sections.append("<h2>Коротко</h2>" + _list(content["summary"]))
    sections.append('<div class="tiles">' + "".join(_tile(slot, stats[slot["slug"]]) for slot in content["slots"]) + "</div>")
    if content.get("bugs"):
        sections.append("<ul>" + "".join(
            f'<li><a href="#{_text(bug["id"])}">{_text(bug["id"])}</a> · {_text(_short_severity(bug["severity"]))} · {_text(bug["title"])}</li>'
            for bug in content["bugs"]) + "</ul>")
    sections += [f"<p>{_text(line)}</p>" for line in content.get("intro", [])]
    # The front is what a lead reads: coverage, questions, bugs. Long tables follow in the appendix.
    if content.get("coverage"):
        sections.append('<h2 id="coverage">Що з вакансії покрито</h2>' + _table(["Напрям", "Що зроблено", "Стан", "Чому частково та що треба"], content["coverage"]))
    if content.get("questions"):
        sections.append("<h2>Питання до команди</h2>" + _list(content["questions"]))
    if content.get("approach"):
        sections.append("<h2>Як тестували</h2>" + _list(content["approach"]))
    if content.get("bugs"):
        sections.append('<a id="bugs"></a><h2>Знайдені проблеми</h2>' + "".join(_bug({"link": cards.get(bug["id"])} | bug, base, stats) for bug in content["bugs"]))
    sections.append("<h2>Чого перевірка не бачить</h2>" + _list([LIMITS_TEXT, *content.get("limits", [])]))
    if content.get("not_tested"):
        sections.append("<h2>Не протестовано</h2>" + _list(content["not_tested"]))
    sections.append("<h2>Додаток</h2><p>Далі подробиці по слотах, чекліст, інструменти та перевірка самих перевірок.</p>")
    sections.append("<h2>Слоти</h2>" + "".join(html for html, _ in slots.values()))
    if content.get("tamper"):
        sections.append(_tamper(content["tamper"], base))
    if content.get("checklist"):
        sections.append("<h2>Базовий релізний чекліст</h2>" + _checklist(base / content["checklist"]))
    for section in content.get("sections", []):
        intro = f"<p>{_text(section['intro'])}</p>" if section.get("intro") else ""
        sections.append(f"<h2>{_text(section['title'])}</h2>{intro}" + _list(section["items"]))
    if content.get("overview"):
        sections.append(_overview(content["overview"], base))
    if content.get("tools"):
        sections.append("<h2>Інструменти та автоматизація</h2>" + _table(
            ["Інструмент", "Команда", "Що робить"], [[t["name"], t["command"], t["what"]] for t in content["tools"]]))
    if content.get("ai"):
        sections.append("<h2>AI у перевірці правил</h2>" + _list(content["ai"]))
    html = (
        f'<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><title>{_text(content["title"])}</title>'
        f"<style>{CSS}{SCREEN_THEME}</style></head><body>{''.join(sections)}{FILTER}</body></html>"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def _move_into_place(built: list[tuple[Path, Path]]) -> None:
    """Each file is first copied beside its target (another drive refuses a move), then the copies are renamed.

    The PDF goes first: a viewer that holds it open refuses the rename, and then nothing has changed.
    """
    staged: list[tuple[Path, Path]] = []
    try:
        for path, target in built:
            target.parent.mkdir(parents=True, exist_ok=True)
            beside = target.with_name(f"{target.name}.new")
            shutil.copyfile(path, beside)
            staged.append((beside, target))
        for beside, target in reversed(staged):
            os.replace(beside, target)
            print(target)
    finally:
        for beside, _ in staged:
            beside.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("content", type=Path)
    parser.add_argument("html", type=Path)
    parser.add_argument("pdf", type=Path, nargs="?")
    parser.add_argument("--base", type=Path, default=TOOLS.parent)
    args = parser.parse_args(argv)
    try:
        content = json.loads(args.content.read_text(encoding="utf-8"))
        args.html.parent.mkdir(parents=True, exist_ok=True)
        # Built beside the target and moved there only after the secret check: a failed report can never be sent.
        with tempfile.TemporaryDirectory(dir=args.html.parent) as scratch:
            built = [(build_full_report(content, args.base, Path(scratch) / args.html.name), args.html)]
            if args.pdf:
                built.append((build_pdf(built[0][0], Path(scratch) / args.pdf.name), args.pdf))
            hits = [hit for path, _ in built for hit in scan_file(path)]
            if hits:
                print(f"DO NOT SEND: {len(hits)} secret hit(s): {hits[0]}", file=sys.stderr)
                return 3
            _move_into_place(built)
        for warning in other_build_pictures([args.base / path for bug in content.get("bugs", []) for path in bug.get("images", [])]):
            print("warning:", warning)
    except Exception as error:  # a named failure, not a traceback (as run_slice does)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
