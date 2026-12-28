"""The test case page of all 12 slots (Ukrainian, one file, goes to the employer).

    py -3.14 -I tools/test_cases/page.py [<out.html>]

Cases come from testcase_gen for each slot's own config; the status of each is case_checks (a verdict, its check, or
not_run with the reason); the slot checks table is results.csv. Nothing is said passed without an observation.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE, Result, Slot, safe, slots  # noqa: E402
from case_checks import case_status  # noqa: E402
from screen_verdicts import Verdict, load  # noqa: E402
import run_all  # noqa: E402
import gate  # noqa: E402
from testcase_gen.generate import _plural, generate_cases  # noqa: E402
from common.shell import SCREEN_THEME  # noqa: E402

REPORTS = BASE / "tools/testdata/deployment" / "report" / "reports"
OUT = REPORTS / "QA_TEST_CASES.html"
RESULTS = BASE / "tools/testdata/testing" / "test_cases" / "results.csv"
# Checks beyond the checklist (negative, recovery, exploratory): one hand-kept row each.
EXTRA = BASE / "tools/testdata/testing" / "test_cases" / "extra_cases.csv"
CHECKLIST_COLUMNS = {"slot_milk": "Milk", "slot_santas_jugs": "Santa's", "slot_glifo_lighthouse": "GLIFO"}
STATUS_WORDS = {"pass": "пройдено", "fail": "не пройдено", "not_run": "не проходилось", "not_applicable": "не стосується"}
# The facts of the checks, as the page says them. results.csv keeps the tool's own English output.
_SEEN = {"seen": "траплявся", "not seen": "не траплявся"}
FACTS_UK = [(re.compile(pattern), words) for pattern, words in (
    (r"(\d+) of (\d+) balance rows decided over (\d+) rounds, (\d+) recording\(s\) unread",
     r"рядки балансу: вирішено \1 з \2 за \3 раундів, нечитаних записів: \4"),
    (r"(\d+) of (\d+) shown balances are balances the server stated", r"\1 з \2 показаних балансів названі сервером"),
    (r"(\d+) of (\d+) shown balances do not match the server: (.+)", r"\1 з \2 показаних балансів не збігаються з сервером: \3"),
    (r"every recording of this slot is empty: the game was never opened", "усі записи слота порожні: гра не відкривалась"),
    (r"no translation of the rule was fetched", "перекладу правила не отримано"),
    (r"no translation holds a text with numbers", "жоден переклад не має тексту з числами"),
    (r"(\d+) of (\d+) bets inside the limits; min (\S+) (seen|not seen), max (\S+) (seen|not seen)",
     lambda m: f"{m[1]} з {m[2]} ставок у межах; мінімум {m[3]} {_SEEN[m[4]]}, максимум {m[5]} {_SEEN[m[6]]}"),
    (r"(\d+) of (\d+) free-spin bonuses ended", r"\1 з \2 бонусів із фріспінами завершились"),
    (r"the config has no free spins", "у конфігурації нема фріспінів"),
    (r"no text promises a bonus chance", "жоден текст не обіцяє шанс бонусу"),
    (r"[\d.]+× in [A-Z0-9_, ]+(?:; [\d.]+× in [A-Z0-9_, ]+)*", lambda m: m[0].replace("× in ", "× у ")),
    (r"texts say (\S+); the button is a picture: compare it on a screenshot",
     r"у текстах \1; кнопка це картинка: звірити на знімку"),
    (r"(\d+) file\(s\) refused in the newest recording, (\d+) across (\d+) recording\(s\)",
     r"відмов файлів в останньому записі: \1, усього \2 у \3 записах"),
    (r"no refused file in (\d+) recording\(s\)", r"відмов файлів нема в жодному з \1 записів"),
    (r"(\d+) of (\d+) rounds: (.+)", lambda m: f"{m[1]} з {m[2]} раундів: "
     + re.sub(r"20\d\d-\d\d-\d\d_", "", m[3]).replace("paid free spins without a gamble", "фріспіни з виграшем без пропозиції подвоєння")),
    (r"the gamble is off in the config and no answer offered one",
     "подвоєння вимкнене в конфігурації, жодна відповідь його не пропонувала"),
    (r"the ban is gone in (.+)", r"заборона зникла: \1"),
    (r"no rule of this slot forbids a gamble", "жодне правило цього слота не забороняє подвоєння"),
    (r"none of the known wrong phrases in (.+)", r"відомих помилкових фраз нема: \1"),
    (r"no known wrong phrase and no doubled word in (.+)", r"відомих помилкових фраз і подвоєних слів нема: \1"),
    (r"the config has no Hold and Win", "у конфігурації нема Hold&Win"),
    (r"the respin counter is right in (\d+) of (\d+) bonuses", r"лічильник респінів правильний у \1 з \2 бонусів"),
    (r"offered without a file: (.+) \((\d+) of (\d+) have one\)", r"запропоновані без файлу: \1 (файл мають \2 з \3)"),
    (r"all (\d+) offered languages have a file", r"усі запропоновані мови (\1) мають файл"),
    (r"(\d+) translation\(s\) hold all (\d+) keys", r"переклади (\1) мають усі ключі (\2)"),
    (r"keys missing: (.+)", lambda m: "бракує ключів: " + m[1].replace(" of ", " з ")),
    (r"the numbers of (\d+) translated texts match", r"числа збігаються в перекладених текстах: \1"),
    (r"the numbers of (\d+) translated texts match; (\d+) of them write a small number as a word \(not judged\)",
     r"числа збігаються в перекладених текстах: \1; у \2 з них мале число написане словом (не оцінювалось)"),
    (r"(\d+) of (\d+) boards judged, (\d+) differ", r"перевірено полів: \1 з \2, розбіжностей: \3"),
    (r"(\d+) claim\(s\) agree with the paytable", r"твердження, що збігаються з пейтейблом: \1"),
    (r"no paytable row found for (.+)", r"у пейтейблі нема рядка для \1"),
    (r"no text says what a symbol pays from or as", "жоден текст не каже, з якої кількості чи як платить символ"),
    (r"(.+): the text says from (\d+), the paytable pays from (\d+)", r"\1: за текстом платить з \2, а за пейтейблом з \3"),
    (r"(\d+) of (\d+) rule rows decided over (\d+) rounds, none wrong",
     r"рядки правил: вирішено \1 з \2 за \3 раундів, неправильних нема"),
    (r"([\d.]+%) in (\d+) of (\d+) places of the config; the texts state no number",
     r"\1 у \2 з \3 місць конфігурації; тексти числа не називають"),
    (r"(\d+) of (\d+) wins of (\d+) bonuses recounted", r"перераховано виграшів: \1 з \2, бонусів: \3"),
    (r"(\d+) of (\d+) bonuses overpaid, (\d+) of (\d+) wins, ([\d.]+) USD",
     r"виплата вища за прочитанням А: бонусів \1 з \2, виграшів \3 з \4, різниця \5 USD"
     r" (усі записи разом із повторними купівлями, тому числа більші, ніж у звіті)"),
    (r"no free-spin bonus was recorded", "бонус із фріспінами не записаний"),
)]


def fact_uk(fact: str) -> str:
    for pattern, words in FACTS_UK:
        if found := pattern.fullmatch(fact):
            return words(found) if callable(words) else found.expand(words)
    return fact


# The name of each check as the page shows it.
TITLES = {
    "check_balance_chain": "Ланцюжок балансу", "check_balance_display": "Баланс на екрані", "check_bet_limits": "Межі ставки",
    "check_bonus_pair": "Бонус має кінець", "check_chance_numbers": "Шанс бонусу в текстах", "check_files_missing": "Файли з сервера",
    "check_gamble_offer": "Коли пропонується подвоєння", "check_gamble_text": "Заборона подвоєння в мовах",
    "check_grammar_known": "Відомі помилки перекладу", "check_holdwin": "Лічильник респінів", "check_lang_files": "Файли мов",
    "check_lang_keys": "Ключі перекладу", "check_lang_numbers": "Числа в перекладах", "check_missed_wins": "Виграші з поля",
    "check_paytable_text": "Тексти проти пейтейбла", "check_round_rules": "Правила раунду", "check_rtp": "RTP у двох місцях",
    "check_wild_multiplier": "Множник Wild у фріспінах",
}
ITEM = re.compile(r"\b(?:REL|CS|RULE|LOC)-\d+[a-z]?(?:\.\d+[a-z]?)?")

HOW = """<h2>Як ми тестуємо</h2>
<p><b>Це демо на віртуальні гроші, а не stage.</b> Доступу до сервера, тестового середовища та справжніх грошей нема,
тому реліз за цією сторінкою не оцінюється: висновок щодо BUG-02 є у звіті. Тут рахуються всі записи, разом із повторними та прогонами всіх слотів; у звіті лише записи глибокої перевірки, тому числа тут більші.</p>
<h3>Рівні</h3>
<ul>
<li>Скрипти перевіряють кожен запис гри: відповіді сервера, конфіг та файли перекладу. Таблиця нагорі кожного слота.</li>
<li>Живі прогони: спіни, вікна, правила та покупки бонусів, по одній за раз.</li>
<li>Вердикт з екрана записується тільки поруч із картинкою.</li>
<li>Кейс без перевірки має статус «не проходилось» та причину.</li>
</ul>
<h3>Пайплайн</h3>
<p>Запис гри → перевірки по 12 слотах → вердикти з екрана → ця сторінка. Ті самі скрипти перебудовують її після
кожного нового прогону.</p>
<h3>Що перевірити не можна</h3>
<p>Stage та продакшен, конфіг оператора. Валюти EUR та UAH кейсами не розписані: пройдені кодом на всіх 12 слотах. Телефони тут емульовані; BUG-07 підтверджено
на справжньому Android.</p>
<h3>Як читати статус</h3>
<p>«Пройдено»: перевірка бачила це, у факті є кількість спостережень. «Не пройдено»: розбіжність із прикладом.
«Не проходилось»: причина у факті.</p>"""

STYLE = """body{font:14px/1.45 system-ui,Segoe UI,sans-serif;margin:0;background:#f7f7f8;color:#1b1b1f}
header{padding:12px 16px;background:#16161a;color:#fff}header h1{margin:0;font-size:18px}
nav{display:flex;flex-wrap:wrap;gap:4px;padding:8px 16px;background:#fff;border-bottom:1px solid #ddd;position:sticky;top:0}
.tab,.filter{border:1px solid #bbb;background:#fff;border-radius:6px;padding:4px 10px;cursor:pointer}
.tab.on,.filter.on{background:#16161a;color:#fff}
section{display:none;padding:12px 16px;max-width:1200px}section.on{display:block}
table{border-collapse:collapse;width:100%;background:#fff;margin:8px 0}th,td{border:1px solid #ddd;padding:4px 8px;vertical-align:top;text-align:left}
th{background:#eee}td ol{margin:4px 0;padding-left:20px}td li{margin-bottom:4px}tr.pass td.st{color:#0a7d32;font-weight:600}tr.fail td.st{color:#b3261e;font-weight:600}tr.not_run td.st{color:#666}
.scroll{overflow-x:auto}small{color:#555}
@media (max-width:600px){section,nav,header{padding-left:8px;padding-right:8px}nav{position:static}}"""

SCRIPT = """const tabs=document.querySelectorAll('.tab'),panels=document.querySelectorAll('section');
tabs.forEach(t=>t.onclick=()=>{tabs.forEach(x=>x.classList.toggle('on',x===t));
panels.forEach(p=>p.classList.toggle('on',p.id===t.dataset.tab));});
document.querySelectorAll('.filter').forEach(f=>f.onclick=()=>{const s=f.closest('section'),want=f.dataset.status;
s.querySelectorAll('.filter').forEach(x=>x.classList.toggle('on',x===f));
s.querySelectorAll('tr[data-status]').forEach(r=>r.hidden=want!=='all'&&r.dataset.status!==want);});"""


def checklist_verdicts(path: Path = REPORTS / "release_checklist_uk.md") -> dict[str, dict[str, str]]:
    """{slot: {item: verdict}} of the checklist columns of the three slots tested in depth."""
    found: dict[str, dict[str, str]] = {name: {} for name in CHECKLIST_COLUMNS}
    header: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "ID":
            header = cells
        elif ITEM.fullmatch(cells[0]):
            if len(cells) != len(header):
                raise ValueError(f"{cells[0]}: the row has {len(cells)} cells, the header {len(header)}")
            for name, column in CHECKLIST_COLUMNS.items():
                found[name][cells[0]] = cells[header.index(column)]
    return found


def collect(which: list[Slot], verdicts: list[Verdict], results: list[dict]) -> list[dict]:
    checklist = checklist_verdicts()
    items = []
    for slot in which:
        item = {"slot": slot.name, "title": slot.name, "build": "", "shared": [], "note": "", "cases": [],
                "checks": [row for row in results if row["slot"] == slot.name], "checklist": checklist.get(slot.name, {})}
        data = slot.data
        if data is None:
            item["note"] = "записів слота нема, кейси не згенеровані"
        else:
            game, math = data["game"], data["game"].get("math", {})
            item["title"] = str(game.get("title") or slot.name)
            item["build"] = f"{math.get('model')} {math.get('version')} {math.get('build')}"
            files = sorted(slot.langs)
            made = generate_cases(slot.name, data, slot.langs.get("en"), files)
            item["cases"] = [(case, case_status(case, slot, verdicts)) for case in made]
        items.append(item)
    for item in items:
        item["shared"] = [other["title"] for other in items
                          if other is not item and item["build"] and other["build"] == item["build"]]
    return items


def evidence_name(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


def _lines(text: str) -> str:
    return "<br>".join(escape(line) for line in text.split("\n"))


def _case_text(case: dict, common: set[str]) -> str:
    """Title, what this case needs beyond the slot's shared preconditions, and each action with what is seen after it."""
    own = [line for line in case.get("precondition", "").split("\n") if line and line not in common]
    actions = case["steps"].split("\n")
    results = case["step_expected"].split("\n\n") if case.get("step_expected") else [case["expected_exact"]]
    if len(results) < len(actions):
        results = [""] * (len(actions) - len(results)) + results
    items = "".join(f"<li>{escape(action)}" + (f"<br><i>Очікувано:</i> {_lines(result)}" if result else "") + "</li>"
                    for action, result in zip(actions, results))
    before = f"<br><small>Передумови: {escape('; '.join(own))}</small>" if own else ""
    return f"<b>{escape(case.get('title', ''))}</b>{before}<ol>{items}</ol>"


def _case_row(case: dict, result: Result, checklist: dict, common: set[str] = frozenset()) -> str:
    beside = sorted({f"{found}: {checklist[found]}" for found in ITEM.findall(case["requirement_source"])
                     if checklist.get(found) not in (None, "—")})
    picture = f'<br><small>доказ (запис чи знімок, надішлю на запит): {escape(evidence_name(result.evidence))}</small>' if result.evidence else ""
    # A checklist mark beside a case that was not run reads as two answers: say which of the two it is.
    label = "цей кейс не проходився; пункт чекліста закрито іншими перевірками" if result.status == "not_run" else "чекліст"
    note = f"<br><small>{label}: {escape('; '.join(beside))}</small>" if beside else ""
    return (f'<tr class="{result.status}" data-status="{result.status}"><td>{escape(case["id"])}<br><small>{escape(case["priority"])}</small></td>'
            f'<td>{_case_text(case, common)}{_combinations(case["rows"]) if "rows" in case else ""}'
            f'<small>{escape(case["requirement_source"])}</small></td>'
            f'<td class="st">{STATUS_WORDS[result.status]}</td><td>{escape(fact_uk(result.fact))}{picture}{note}</td></tr>')


# A case waits for a random event when nothing but luck (or a developer's cheat) brings it about.
EVENT = re.compile(r"доки .*випаде|тримати \d+ скатер|рідкісна подія")
CHEATS = ("<p>Ці кейси чекають на випадкову подію: потрібну комбінацію на демо не викликати. Щоб пройти їх цілком, у команді "
          "потрібні чіти гри (дозвіл розробника викликати будь-яку комбінацію). Зараз статус мають лише ті, що випали в записах.</p>")


def by_event(case: dict) -> bool:
    return bool(EVENT.search(case["steps"]))


def fold(slot: str, cases: list[tuple[dict, Result]]) -> list[tuple[dict, Result]]:
    """One payout case per slot: its combinations are rows inside it, each with its own status."""
    rows = [(case, result) for case, result in cases if case["feature"] == "paytable"]
    if not rows:
        return list(cases)
    seen = sum(result.status in ("pass", "fail") for _, result in rows)
    wrong = sum(result.status == "fail" for _, result in rows)
    status = "fail" if wrong else "pass" if seen == len(rows) else "not_run"
    fact = f"комбінацій: {len(rows)}; перевірено {seen} з {len(rows)}" + (f", не зійшлося {wrong}" if wrong else "")
    whole = {"id": f"TC-{slot.removeprefix('slot_').upper()}-PAYOUTS", "feature": "paytable", "priority": "High", "rows": rows,
             "requirement_source": "initial_state settings.paytable; REL-1.1", "expected_exact": "Кожен виграш дорівнює рядку таблиці нижче",
             "title": "Кожна комбінація таблиці виплат платить свою суму",
             "steps": "Зіграти спіни, доки випаде кожна комбінація таблиці\nЗвірити кожен виграш із таблицею комбінацій",
             "step_expected": "Комбінація показана на барабанах\n\nКожен виграш дорівнює рядку таблиці нижче"}
    folded = [(case, result) for case, result in cases if case["feature"] != "paytable"]
    at = next(i for i, (case, _) in enumerate(cases) if case["feature"] == "paytable")
    folded.insert(at, (whole, Result(status, fact)))
    return folded


def _combinations(rows: list[tuple[dict, Result]]) -> str:
    body = "".join(f'<tr class="{r.status}"><td>{escape(c["expected_exact"])}</td><td class="st">{STATUS_WORDS[r.status]}</td>'
                   f'<td>{escape(fact_uk(r.fact))}</td></tr>' for c, r in rows)
    return f"<details><summary>таблиця комбінацій ({len(rows)})</summary><table>{body}</table></details>"


def _slot_panel(item: dict, counts: Counter) -> str:
    head = f'<h2>{escape(item["title"])}</h2><p><small>{escape(item["slot"])} · білд {escape(item["build"])}</small></p>'
    if item["shared"]:
        head += f'<p>Той самий білд математики, що й у: {escape(", ".join(item["shared"]))}.</p>'
    if item["note"]:
        return head + f'<p>{escape(item["note"])}.</p>'
    totals = ", ".join(f"{STATUS_WORDS[s]} {counts[s]}" for s in STATUS_WORDS if counts[s])
    waiting = _plural(counts["not_run"], "кейс не проходився", "кейси не проходились", "кейсів не проходились")
    head += f"<p>Кейсів: {sum(counts.values())}. {totals}.</p><p>Sign-off слота: не підписано (демо; {waiting}).</p>"
    for case, _ in item["cases"]:
        if "rows" in case:
            judged = sum(result.status in ("pass", "fail") for _, result in case["rows"])
            head += f"<p>Комбінацій виплат перевірено: {judged} з {len(case['rows'])} (усі зібрані в один кейс).</p>"
    checks = "".join(f'<tr class="{escape(r["status"])}"><td>{escape(TITLES.get(r["check"], r["check"]))}</td><td class="st">{STATUS_WORDS.get(r["status"], escape(r["status"]))}</td>'
                     f'<td>{escape(fact_uk(r["fact"]))}</td></tr>' for r in item["checks"])
    table = f'<h3>Перевірки слота</h3><div class="scroll"><table><tr><th>Перевірка</th><th>Статус</th><th>Факт (вивід перевірки)</th></tr>{checks}</table></div>' if checks else ""
    buttons = '<button class="filter on" data-status="all">усі</button>' + "".join(
        f'<button class="filter" data-status="{s}">{STATUS_WORDS[s]} ({counts[s]})</button>' for s in STATUS_WORDS if counts[s])
    waits = [case.get("rows") is not None or by_event(case) for case, _ in item["cases"]]
    parts = ""
    given = [set(case["precondition"].split("\n")) for case, _ in item["cases"] if case.get("precondition")]
    common = set.intersection(*given) if given else set()
    if common:
        first = next(case["precondition"].split("\n") for case, _ in item["cases"] if case.get("precondition"))
        head_cases = "<p>Передумови для всіх кейсів слота:</p><ul>" + "".join(f"<li>{escape(line)}</li>" for line in first if line in common) + "</ul>"
    else:
        head_cases = ""
    for title, note, wanted in (("Основний набір", "", False), ("За подією (потрібен чіт)", CHEATS, True)):
        rows = "".join(_case_row(case, result, item["checklist"], common) for (case, result), event in zip(item["cases"], waits) if event is wanted)
        if rows:
            parts += (f'<h4>{title}</h4>{note}<div class="scroll"><table><tr><th>ID</th><th>Кейс</th>'
                      f"<th>Статус</th><th>Факт</th></tr>{rows}</table></div>")
    return head + table + f"<h3>Тест-кейси</h3>{head_cases}<p>{buttons}</p>{parts}"


def load_extra(path: Path = EXTRA) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _extra_panel(rows: list[dict]) -> str:
    body = "".join(f'<tr class="{escape(r["status"])}"><td>{escape(r["id"])}</td><td>{escape(r["slots"])}</td>'
                   f'<td>{escape(r["title"])}<br><small>{escape(r["steps"])}</small></td><td>{escape(r["expected"])}</td>'
                   f'<td class="st">{STATUS_WORDS.get(r["status"], escape(r["status"]))}</td><td>{escape(fact_uk(r["fact"]))}</td>'
                   f'<td>{escape(r["not_checked"])}</td></tr>' for r in rows)
    return ('<h2>Поза чеклістом</h2><p>Негативні перевірки, відновлення та вільні сесії.</p><div class="scroll"><table>'
            '<tr><th>ID</th><th>Слоти</th><th>Що пробували</th><th>Очікували</th><th>Статус</th><th>Факт</th><th>Не перевірено</th></tr>'
            f'{body}</table></div>')


def _counting_note(items: list[dict]) -> str:
    """The documents count every payout combination as a case; the page folds them, so it says both numbers."""
    deep = [item for item in items if item["slot"] in CHECKLIST_COLUMNS and item["cases"]]
    full = sum(len(item["cases"]) for item in deep)
    shown = sum(len(fold(item["slot"], item["cases"])) for item in deep)
    if full == shown:
        return ""
    names = ", ".join(escape(item["title"]) for item in deep)
    return (f"<p>У слотах глибокої перевірки ({names}) кейсів {full}, якщо рахувати кожну комбінацію виплат окремо. "
            f"На цій сторінці комбінації кожного слота зібрані в один кейс, тому тут їх {shown}.</p>")


def render(items: list[dict], extra: list[dict] = (), bugs: list[dict] = ()) -> str:
    note = _counting_note(items)
    items = [item | {"cases": fold(item["slot"], item["cases"])} for item in items]
    counts = {item["slot"]: Counter(result.status for _, result in item["cases"]) for item in items}
    tabs = '<button class="tab on" data-tab="how">Як ми тестуємо</button>' + "".join(
        f'<button class="tab" data-tab="{escape(item["slot"])}">{escape(item["title"])}</button>' for item in items)
    panels = f'<section class="on" id="how">{HOW}{note}{gate.render(items, bugs) if bugs else ""}</section>' + "".join(
        f'<section id="{escape(item["slot"])}">{_slot_panel(item, counts[item["slot"]])}</section>' for item in items)
    if extra:
        tabs += '<button class="tab" data-tab="extra">Поза чеклістом</button>'
        panels += f'<section id="extra">{_extra_panel(extra)}</section>'
    data = json.dumps({slot: dict(c) for slot, c in counts.items()}).replace("<", "\\u003c")
    return (f'<!doctype html>\n<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>ATATA · тест-кейси 12 слотів</title><style>{STYLE}{SCREEN_THEME}</style></head><body>"
            f"<header><h1>Тест-кейси 12 слотів · демо, не stage</h1></header><nav>{tabs}</nav>{panels}"
            f'<script type="application/json" id="counts">{data}</script><script>{SCRIPT}</script></body></html>\n')


def build(out: Path = OUT) -> Path:
    results = []
    if RESULTS.exists():
        with RESULTS.open(encoding="utf-8-sig", newline="") as handle:
            results = list(csv.DictReader(handle))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    content = REPORTS / "report_content.json"
    bugs = json.loads(content.read_text(encoding="utf-8"))["bugs"] if content.exists() else []
    html = render(collect(slots(), load(), results), load_extra(), bugs)
    if "the check crashed" in html or "ConfigError:" in html:  # a broken check reads as "not run": never publish that
        raise RuntimeError("a case check crashed: the page is not rewritten")
    out.write_text(html, encoding="utf-8")
    return out


def main(argv: list[str]) -> int:
    run_all.run(slots(), RESULTS)  # the slot tables are of today's recordings, not of an older run
    # A crashed check reads as "not run" on the page: the page that is sent is not rewritten from such results.
    crashed = [line for line in RESULTS.read_text(encoding="utf-8-sig").splitlines() if "the check crashed" in line]
    if crashed:
        print(*crashed, sep="\n")
        return 1
    print(build(Path(argv[0]) if argv else OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
