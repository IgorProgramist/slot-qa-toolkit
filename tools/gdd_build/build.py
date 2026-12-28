"""Build the offline GDD page of the demo slots (spec F02).

Every number comes from the initial_state data of a recorded run; the words come from content_uk.json.
    py -3.14 -I tools/gdd_build/build.py
"""

import base64
import collections
import csv
import io
import io
import json
import re
import sys
from html import escape
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
BASE = TOOLS.parent
CONTENT = Path(__file__).with_name("content_uk.json")
EVIDENCE = BASE / "tools/testdata/deployment" / "report" / "evidence"
REPORTS = BASE / "tools/testdata/deployment" / "report" / "reports"
OUT = REPORTS / "ATATA_GDD_uk.html"
sys.path[:0] = [str(TOOLS), str(TOOLS / "slot_inventory")]
from common.evidence_scan import scan_file  # noqa: E402
from common.verdicts import Verdict  # noqa: E402


def _money(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ")


def _num(value: float) -> str:
    return f"{value:g}"


def _plural(count: int, one: str, few: str, many: str) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return one
    return few if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14) else many


def symbol_names(lang: dict) -> dict[str, str]:
    """Symbol names as the game's own translation file gives them: SYM_H1 or symbol.H1."""
    found = {}
    for key, value in lang.items():
        match = re.fullmatch(r"(?:SYM_|symbol\.)([A-Z0-9]{1,3})", key)
        if match:
            found[match.group(1)] = str(value)
    return found


def passport(game: dict, hints: dict | None = None) -> list[tuple[str, str]]:
    math, limits, settings = game["math"], game["betLimits"], game["settings"]
    money, hints = game["currency"], hints or {}
    rows = [
        ("Математична модель", str(math["model"])),
        ("Версія / збірка", f"{math.get('version') or 'не вказана'} / {math.get('build') or 'не вказана'}"),
        ("RTP", f"{_num(round(math['rtp'] * 100, 2))}%"),
        ("Волатильність", {"low": "низька", "medium": "середня", "high": "висока"}.get(
            math.get("volatility"), math.get("volatility") or "не вказана")),
    ]
    grid = settings.get("grid")
    if grid:
        heights, reels = grid["rows"], grid["reels"]
        same = len(set(heights)) == 1
        reel_word = _plural(reels, "барабан", "барабани", "барабанів")
        if same and hints.get("horizontal_reels"):
            place = _plural(heights[0], "позиція", "позиції", "позицій")
            rows.append(("Сітка", f"{reels} горизонтальних {reel_word} × {heights[0]} {place}"))
        else:
            height = heights[0] if same else heights
            word = _plural(height, "ряд", "ряди", "рядів") if same else "рядів"
            rows.append(("Сітка", f"{reels} {reel_word} × {height} {word}"))
    elif hints.get("grid"):
        rows.append(("Сітка", f"{hints['grid']} (з тексту правил)"))
    if settings.get("ways"):
        rows.append(("Способи виграшу", str(settings["ways"])))
    elif settings.get("paylines"):
        rows.append(("Лінії", str(len(settings["paylines"]))))
    elif hints.get("lines"):
        rows.append(("Лінії", f"{hints['lines']} (з тексту правил)"))
    rows.append(("Ставка", f"{limits['minBet']:.2f} – {limits['maxBet']:.2f} {money} "
                           f"(крок {limits['step']:.2f}, за замовчуванням {limits['defaultBet']:.2f})"))
    if settings.get("maxMultiplier"):
        cap = settings["maxMultiplier"]
        rows.append(("Максимальний виграш", f"{_num(cap)}× ставки ({_money(cap * limits['maxBet'])} {money})"))
    rows.append(("Gamble (ризик-гра)", "є" if game.get("gambleEnabled") else "немає"))
    return rows


def line_svg(rows: list[int], line: list[int], horizontal: bool = False) -> str:
    side = 14
    cells = []
    for reel, height in enumerate(rows):
        for row in range(height):
            mark = ' class="hit"' if reel < len(line) and line[reel] == row else ""
            x, y = (row, reel) if horizontal else (reel, row)
            cells.append(f'<rect{mark} x="{x * side + 1}" y="{y * side + 1}" width="{side - 2}" height="{side - 2}"/>')
    width, tall = (max(rows), len(rows)) if horizontal else (len(rows), max(rows))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width * side}" height="{tall * side}">{"".join(cells)}</svg>'


def paytable_rows(game: dict, names: dict, factor: float) -> list[tuple[str, dict[str, str]]]:
    bet = game["betLimits"]["defaultBet"]
    return [
        (f"{names[symbol]} ({symbol})" if symbol in names else symbol,
         {kind: f"{_num(pay)}× ({_money(pay * bet * (factor or 1))})" for kind, pay in pays.items()})
        for symbol, pays in (game["settings"].get("paytable") or {}).items()
    ]


MODES = {"base": "Базовий спін", "ante": "Double Chance", "bonus": "Купівля Free spins", "holdwin": "Купівля Hold and Win",
         "bonus_standard": "Купівля Standard", "bonus_premium": "Купівля Premium", "bonus_luxury": "Купівля Luxury",
         "buy_S1": "Купівля MULTI", "buy_S2": "Купівля EXPAND", "buy_S3": "Купівля BOOST", "buy_S123": "Купівля всіх трьох"}


def mode_label(name: str) -> str:
    return MODES.get(name, name)


def mode_rows(game: dict) -> list[tuple[str, str, str, str]]:
    bet, money = game["betLimits"]["defaultBet"], game["currency"]
    return [(mode_label(mode["name"]), f"{_num(mode['cost'])}×", f"{_money(mode['cost'] * bet)} {money}", f"{_money(mode['maxBet'])} {money}")
            for mode in game["modes"]]


def _table(head: list[str], rows: list) -> str:
    top = "".join(f"<th>{escape(str(cell))}</th>" for cell in head)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><tr>{top}</tr>{body}</table>" if head else f"<table>{body}</table>"


def _bonus_rows(game: dict) -> list[tuple[str, str]]:
    bet, money = game["betLimits"]["defaultBet"], game["currency"]
    rows = []
    for bonus in game["settings"].get("bonusGames") or []:
        kind = {"freeSpins": "Free spins", "holdWin": "Hold and Win"}.get(bonus.get("kind"), str(bonus.get("kind")))
        for count, spins in (bonus.get("spins") or {}).items():
            rows.append((kind, f"{count} Scatter = {spins} фріспінів"))
        for count, spins in (bonus.get("retrigger") or {}).items():
            rows.append((f"{kind}: повтор", f"{count} Scatter = +{spins}"))
        prices = [f"{_num(entry['cost'])}×" for entry in bonus.get("buy") or []]
        buys = ", ".join(prices)
        rows.append((kind, f"{'випадає у грі' if bonus.get('natural') else 'тільки купівля'}; купівля: {buys or 'немає'}"))
    for name, skin in ((game.get("config") or {}).get("coinSkins") or {}).items():
        rows.append((f"Монета {name}", f"{_num(skin)}× ставки ({_money(skin * bet)} {money})"))
    return rows


def _flow_svg(game: dict) -> str:
    bonuses = [{"freeSpins": "Free spins", "holdWin": "Hold and Win"}.get(b.get("kind"), "Бонус")
               for b in game["settings"].get("bonusGames") or []]
    steps = ["Ставка", "Спін (сервер)", "Виграш за лініями чи ways"]
    boxes, x = [], 4
    for step in steps:
        boxes.append(f'<rect class="box" x="{x}" y="4" width="190" height="34" rx="6"/><text x="{x + 95}" y="26">{step}</text>')
        x += 210
    boxes.append(f'<rect class="box" x="{x}" y="4" width="150" height="34" rx="6"/><text x="{x + 75}" y="26">Баланс</text>')
    y = 60
    for name in bonuses:
        boxes.append(f'<path d="M309 38 V{y + 17} H424"/><rect class="box bonus" x="424" y="{y}" width="190" height="34" rx="6"/>'
                     f'<text x="519" y="{y + 22}">{name}</text><path d="M614 {y + 17} H{x + 75} V38"/>')
        y += 46
    boxes.append(f'<path d="M194 21 H214 M404 21 H424 M614 21 H{x}"/>')
    return (f'<svg class="flow" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {x + 160} {max(y, 46)}">{"".join(boxes)}</svg>')


_SPECIALS = {"collectorHit": "монета-збирач", "payerHit": "монета-платник", "fakeCollectorHit": "хибний збирач",
             "expandReels": "розширення Wild на барабан"}


def _span(values: list) -> str:
    low, high = _num(min(values)), _num(max(values))
    return low if low == high else f"{low} – {high}"


def bonus_seen(spins: list[dict]) -> list[tuple[str, str]]:
    """What the recorded bonuses did; `spins` are the `data` objects of spin answers. Wins are in bets."""
    free, hold, retriggers, unfinished = [], [], 0, 0
    specials: collections.Counter = collections.Counter()
    for data in spins:
        bet = data.get("bet")
        steps = (data.get("round") or {}).get("state") or []
        kinds = collections.Counter(step.get("type") for step in steps)
        specials.update({name: kinds[name] for name in _SPECIALS if kinds[name]})
        retriggers += kinds["freeSpinRetrigger"]
        amount = {step.get("type"): step.get("amount") for step in steps if step.get("amount") is not None}
        if kinds["freeSpinTrigger"] and bet:
            start = next(step.get("totalFs") for step in steps if step.get("type") == "freeSpinTrigger")
            if "freeSpinEnd" in amount:
                free.append((start, amount["freeSpinEnd"] / bet))
            else:
                unfinished += 1
        if kinds["holdWinTrigger"] and bet:
            # two step formats: updateHoldWinSpins/holdWinEnd and respin/finalWin
            end = amount.get("holdWinEnd", amount.get("finalWin"))
            if end is None:
                unfinished += 1
            else:
                hold.append((kinds["updateHoldWinSpins"] or kinds["respin"], end / bet))
    rows: list[tuple[str, str]] = []
    if free:
        rows += [("Фріспін-бонусів", str(len(free))),
                 ("Спінів на старті", ", ".join(_num(n) for n in sorted({n for n, _ in free}))),
                 ("Повторних запусків", str(retriggers)),
                 ("Виграш бонусу в ставках", _span([round(w, 2) for _, w in free]))]
    if hold:
        rows += [("Hold and Win бонусів", str(len(hold))),
                 ("Респінів у бонусі", _span([n for n, _ in hold])),
                 ("Виграш Hold and Win в ставках", _span([round(w, 2) for _, w in hold]))]
    if rows and specials:
        rows.append(("Особливі механіки в записах",
                     ", ".join(f"{_SPECIALS[name]}: {count}" for name, count in sorted(specials.items()))))
    if unfinished:
        rows.append(("Без запису кінця", str(unfinished)))
    return rows or [("Бонусів у записах", "не було")]


def acceptance(game: dict) -> list[tuple[str, str]]:
    """Checks a tester can pass or fail, every number from initial_state."""
    limits, settings, money = game["betLimits"], game["settings"], game["currency"]
    low, high, step = limits["minBet"], limits["maxBet"], limits["step"]
    rows = [("Ставка", f"приймає {low:.2f} та {high:.2f}, не приймає {low - step:.2f} та {high + step:.2f}")]
    for mode in game["modes"]:
        if mode["name"] != "base":
            default = limits["defaultBet"]
            rows.append((f"Ціна {mode['name']}",
                         f"{_num(mode['cost'])} ставок: {mode['cost'] * default:.2f} {money} при ставці {default:.2f}"))
    for bonus in settings.get("bonusGames") or []:
        if bonus.get("spins"):
            rows.append(("Фріспіни за Scatter", ", ".join(f"{k} → {v}" for k, v in bonus["spins"].items())))
        if bonus.get("retrigger"):
            rows.append(("Повторний запуск", ", ".join(f"{k} → +{v}" for k, v in bonus["retrigger"].items())))
    if settings.get("maxMultiplier"):
        rows.append(("Стеля виграшу", f"{_num(settings['maxMultiplier'])}× ставки, більше не платить"))
    if game.get("gambleEnabled") and game.get("gambleMaxAttempts"):
        rows.append(("Gamble", f"не більше {game['gambleMaxAttempts']} спроб поспіль"))
    rows.append(("Баланс", "після раунду = до раунду − списано + виграш, виграш зараховано один раз"))
    return rows


def rules_block(text: dict) -> str:
    """The main rules of the slot's paytable, as content_uk.json words them."""
    if not text.get("main_rules"):
        return ""
    return "<h3>Головні правила з пейтейбла</h3>" + _table(["Тема", "Правило"], text["main_rules"])


def write_rules_csv(content: dict, out: Path) -> Path:
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["slot", "topic", "rule"])
    writer.writerows([slot, *rule] for slot, own in content["slots"].items() for rule in own.get("main_rules", []))
    data = text.getvalue().encode("utf-8-sig")
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.is_file() or out.read_bytes() != data:  # a viewer may hold the file open: do not write it for nothing
        out.write_bytes(data)
    return out


def _game_tab(record: dict, text: dict) -> str:
    game, settings = record["game"], record["game"]["settings"]
    parts = [f'<section id="{record["slot"]}"><h2>{escape(game["title"])}</h2><p>{escape(text.get("about", ""))}</p>']
    parts += ["<h3>Паспорт</h3>", _table([], passport(game, text))]
    for path, caption in record["images"]:
        parts.append(f'<figure><img src="{path}" alt="{escape(caption)}"><figcaption>{escape(caption)}</figcaption></figure>')
    lines, grid = settings.get("paylines"), settings.get("grid")
    if lines and grid and not settings.get("ways"):
        parts.append("<h3>Лінії виплат</h3><div class=\"lines\">")
        parts += [f"<span>{number}<br>{line_svg(grid['rows'], line, bool(text.get("horizontal_reels")))}</span>" for number, line in enumerate(lines, 1)]
        parts.append("</div>")
    rows = paytable_rows(game, record["names"], record["factor"])
    if rows:
        kinds = sorted({kind for _, pays in rows for kind in pays}, key=int)
        factor = f" (множник лінії {_num(record['factor'])})" if record["factor"] else ""
        parts.append(f"<h3>Таблиця виплат</h3><p class=\"note\">Значення з конфігу; у дужках сума в {escape(game['currency'])} "
                     f"при ставці {game['betLimits']['defaultBet']:.2f}{factor}.</p>")
        if any(symbol not in record["names"] for symbol in settings["paytable"]):
            parts.append('<p class="note">Коди без назви (H1, L3 тощо) взяті з конфігу: гра не називає ці символи в '
                         'своїх текстах, картинки видно на знімках.</p>')
        parts.append(_table(["Символ", *[f"{k} в ряд" for k in kinds]], [[name, *[pays.get(k, "—") for k in kinds]] for name, pays in rows]))
    parts.append(rules_block(text))
    if text.get("features"):
        parts += ["<h3>Механіки</h3>", _table(["Механіка", "Як працює"], text["features"])]
    if _bonus_rows(game):
        parts += ["<h3>Бонуси та монети з конфігу</h3>", _table(["Що", "Значення"], _bonus_rows(game))]
    parts += ["<h3>Режими та ціни</h3>", _table(["Режим", "Ціна", f"При ставці {game['betLimits']['defaultBet']:.2f}", "Максимальна ставка"], mode_rows(game))]
    parts += ["<h3>Потік раунду</h3>", _flow_svg(game)]
    if record.get("seen"):
        parts += ["<h3>Бонуси в записах</h3>", _table(["Що бачено", "Значення"], record["seen"])]
    parts += ["<h3>Критерії приймання</h3>", _table(["Перевірка", "Очікуване"], acceptance(game))]
    if record["checked"]:
        parts += ["<h3>Що перевірено</h3>", _table(["Перевірка", "Результат"], record["checked"])]
    if text.get("questions"):
        parts.append("<h3>Відкриті питання до команди</h3><ul>" + "".join(f"<li>{escape(q)}</li>" for q in text["questions"]) + "</ul>")
    return "".join(parts) + "</section>"


STYLE = """body{margin:0;background:#12131a;color:#e8e8ee;font:15px/1.5 Segoe UI,Arial,sans-serif}
nav{position:sticky;top:0;background:#1b1d27;padding:8px;display:flex;flex-wrap:wrap;gap:6px}
button{background:#2a2d3b;color:#e8e8ee;border:0;border-radius:6px;padding:7px 12px;cursor:pointer}
button.on{background:#ffc83d;color:#111}
section{max-width:1000px;margin:0 auto;padding:16px}.js section{display:none}.js section.on{display:block}
table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid #333749;padding:5px 9px;text-align:left;vertical-align:top}
th{background:#22242f}img{max-width:100%;border-radius:8px}figure{margin:12px 0}figcaption,.note{color:#9a9db0;font-size:13px}
.lines{display:flex;flex-wrap:wrap;gap:10px;font-size:12px}.lines rect{fill:#2a2d3b}.lines rect.hit{fill:#ffc83d}
.flow{width:100%;height:auto}.flow .box{fill:#22242f;stroke:#ffc83d}.flow .bonus{stroke:#6fd0ff}
.flow text{fill:#e8e8ee;font-size:13px;text-anchor:middle}.flow path{fill:none;stroke:#9a9db0}
@media(max-width:700px){nav{position:static}}"""
SCRIPT = """document.documentElement.classList.add('js');
const tabs=[...document.querySelectorAll('nav button')];
function show(id){tabs.forEach(b=>b.classList.toggle('on',b.dataset.tab===id));
document.querySelectorAll('section').forEach(s=>s.classList.toggle('on',s.id===id));scrollTo(0,0)}
tabs.forEach(b=>b.addEventListener('click',()=>show(b.dataset.tab)));show('common');"""


def slot_text(content: dict, own: dict) -> dict:
    """The words of one slot: those of its family first, then its own."""
    family = content.get("families", {}).get(own.get("family"), {})
    return {**own, **{key: [*family.get(key, []), *own.get(key, [])] for key in ("features", "questions")}}


def pick(folder: Path, pattern: str) -> Path:
    found = sorted(folder.glob(pattern))
    if not found:
        raise FileNotFoundError(f"no picture {pattern} in {folder}")
    return found[-1]


def render(records: list[dict], content: dict) -> str:
    nav = '<button data-tab="common">Загальне</button>' + "".join(
        f'<button data-tab="{r["slot"]}">{escape(r["game"]["title"])}</button>' for r in records)
    compare = []
    for r in records:
        rows = dict(passport(r["game"], slot_text(content, content["slots"].get(r["slot"], {}))))
        compare.append([r["game"]["title"], rows.get("Сітка", "не вказана"),
                        rows.get("Лінії") or rows.get("Способи виграшу", "—"), rows["RTP"], rows["Волатильність"],
                        _num(r["game"]["settings"].get("maxMultiplier") or 0) + "×"])
    common = ['<section id="common"><h1>ATATA demo: GDD слотів</h1>']
    common += [f"<p>{escape(text)}</p>" for text in content["intro"]]
    for title, rows in content.get("common", []):
        common += [f"<h3>{escape(title)}</h3>", _table(["Правило", "Опис"], rows)]
    common += ["<h3>Порівняння ігор</h3>", _table(["Гра", "Сітка", "Лінії / ways", "RTP", "Волатильність", "Макс. виграш"], compare), "</section>"]
    tabs = "".join(_game_tab(r, slot_text(content, content["slots"].get(r["slot"], {}))) for r in records)
    return ('<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><title>ATATA demo: GDD</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}</style></head>'
            f"<body><nav>{nav}</nav>{''.join(common)}{tabs}<script>{SCRIPT}</script></body></html>")


def _picture(path: Path, width: int = 960) -> str:
    from PIL import Image

    with Image.open(path) as image:
        small = image.convert("RGB")
        small.thumbnail((width, width))
        buffer = io.BytesIO()
        small.save(buffer, "JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _line_factor(files: list[Path]) -> float | None:
    seen = collections.Counter(float(value) for path in files
                               for value in re.findall(r'lineMultiplier\\?":\s*([0-9.]+)', path.read_text(encoding="utf-8")))
    return seen.most_common(1)[0][0] if seen else None


def _checked(files: list[Path], bugs: list[dict]) -> list[tuple[str, str]]:
    """The same counting as the report (report_build.full._counts), so the two documents agree."""
    from common.frames import read_frames
    from report_build.full import _counts, _spins
    from run_slice import analyse

    captures, paid = [], 0
    for path in files:
        try:
            if path.stat().st_size and read_frames(path) and _spins(path):
                analyse(path)
                captures.append(path)
        except ValueError as error:
            print("skipped", path.parent.parent.name, path.parent.name, str(error)[:120])
    counts, _, rounds = _counts(captures)
    for path in captures:
        paid += sum(1 for f in analyse(path)[0] if f.id.startswith("WIN ") and f.verdict.value != "not_observed")
    rows = [("Записаних раундів", str(rounds)),
            ("Перевірки збіглися / розійшлися / не спостерігались",
             f"{counts[Verdict.MATCH]} / {counts[Verdict.MISMATCH]} / {counts[Verdict.NOT_OBSERVED]}"),
            ("Із них виграшів ліній звірено з таблицею виплат", str(paid))]
    rows += [(bug["id"], f"{bug['severity']}: {bug['title']}") for bug in bugs]
    return rows


def _first_stamp(path: Path) -> str:
    """The time of the first frame: folder names do not sort by time."""
    with path.open(encoding="utf-8") as handle:
        found = re.search(r'"ts":\s*"([^"]+)"', handle.readline())
    return found.group(1) if found else ""


def _lang_names(slot: str) -> dict[str, str]:
    path = BASE / "tools/testdata/testing" / "real_samples" / "lang" / slot / "lang_en.json"
    if not path.exists():
        return {}
    flat, todo = {}, [("", json.loads(path.read_text(encoding="utf-8-sig")))]
    while todo:
        prefix, node = todo.pop()
        for key, value in node.items():
            if isinstance(value, dict):
                todo.append((f"{prefix}{key}.", value))
            else:
                flat[prefix + key] = value
    return symbol_names(flat)


def _spin_answers(files: list[Path]) -> list[dict]:
    """`data` of every spin answer in the recordings of one slot."""
    from config_check.missed import load

    answers = []
    for path in files:
        if not path.stat().st_size:
            continue
        try:
            spins, _ = load(path)
        except ValueError as error:
            print("skipped", path.parent.parent.name, path.parent.name, str(error)[:120])
            continue
        for spin in spins:
            body = spin.ack.data[0] if isinstance(spin.ack.data, list) and spin.ack.data else None
            data = body.get("data") if isinstance(body, dict) else None
            if isinstance(data, dict):
                answers.append(data)
    return answers


def main() -> int:
    from inventory import other_build_pictures, read_initial_data

    content = json.loads(CONTENT.read_text(encoding="utf-8"))
    bugs = {bug["id"]: bug for bug in json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))["bugs"]}
    with (BASE / "tools/testdata/testing" / "real_samples" / "slot_inventory.csv").open(encoding="utf-8-sig") as handle:
        slots = [row["slot"] for row in csv.DictReader(handle)]
    records = []
    for slot in slots:
        files = sorted((EVIDENCE / slot).glob("*/frames.jsonl"))
        stamped = sorted(files, key=_first_stamp)
        data = next((found for path in reversed(stamped) if (found := read_initial_data(path))), None)
        if data is None:
            print("no initial_state:", slot)
            return 1
        text = content["slots"].get(slot, {})
        for warning in other_build_pictures([pick(EVIDENCE / slot, name) for name, _ in text.get("images", [])]):
            print("warning:", warning)
        records.append({
            "slot": slot,
            "game": data["game"],
            "names": {**_lang_names(slot), **text.get("names", {})},
            "factor": _line_factor(files),
            "images": [(_picture(pick(EVIDENCE / slot, name)), caption) for name, caption in text.get("images", [])],
            "checked": _checked(files, [bugs[i] for i in text.get("bugs", [])]),
            "seen": bonus_seen(_spin_answers(files)),
        })
    write_rules_csv(content, BASE / "tools/testdata/testing" / "rules" / "main_rules.csv")
    beside = OUT.with_name(OUT.name + ".new")
    beside.write_text(render(records, content), encoding="utf-8", newline="\n")
    hits = scan_file(beside)
    if hits:
        beside.unlink()
        print("DO NOT PUBLISH: the page holds", len(hits), "secret-like values")
        return 3
    beside.replace(OUT)
    print(OUT, len(records), "slots", OUT.stat().st_size // 1024, "KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
