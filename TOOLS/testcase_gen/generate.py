"""Test cases of one slot, generated from its own `initial_state` config (Ukrainian text, exact numbers, a source per row).

    py -3.14 -I TOOLS/testcase_gen/generate.py <frames.jsonl> <slot> <out.csv> [lang_en.json]

No model is involved: a number in a case is read from the config, is the product of two config numbers, or is
copied from the slot's own rules text; mechanic cases (rule_cases.py) name the rules key they come from. Every case
has a key (feature + source) and an id made from that key, so a new case does not renumber the old ones. Release
checklist items no case covers are listed with their reason (reasons_without_case).
"""

import csv
import hashlib
import json
import re
import sys
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.config import GameConfig, parse_initial_state  # noqa: E402
from slot_inventory.inventory import read_initial_data  # noqa: E402
from testcase_gen.rule_cases import RULE_SETS  # noqa: E402

COLUMNS = (
    "id", "feature", "requirement_source", "precondition", "steps", "expected_exact", "priority", "bug_class",
    "status", "evidence", "human_verified", "key",
)
OFFERED = ("en", "es", "pt", "hy", "ka", "he", "ru", "uk")  # the language window of the demo
# One list of window sizes: the desktop of the recorded runs and a phone both ways.
VIEWPORTS = ((1920, 1080, "десктоп", "REL-10.1"), (375, 812, "телефон, портрет", "REL-10.2"),
             (812, 375, "телефон, альбом", "REL-10.2"))
# Where the slot's lang file names each bought mode as the player sees it.
_TILE_KEYS = {
    "bonus": ("buy.fs.title", "BONUS_BUY_FS_TITLE"), "holdwin": ("buy.hw.title", "BONUS_BUY_HOLD_TITLE"),
    "bonus_standard": ("BONUS_BUY_STANDARD_TITLE",), "bonus_premium": ("BONUS_BUY_PREMIUM_TITLE",),
    "bonus_luxury": ("BONUS_BUY_LUXURY_TITLE",), "buy_S1": ("PT_BB_1",), "buy_S2": ("PT_BB_2",),
    "buy_S3": ("PT_BB_3",), "buy_S123": ("PT_BB_4",),
}
OPEN = "Демо слота відкрите, стартові вікна пройдені, баланс видно"


def _tile(mode: str, lang: dict) -> str:
    if not lang:
        return mode
    text = next((str(lang[key]) for key in _TILE_KEYS.get(mode, ()) if lang.get(key)), "")
    if not text:
        raise ValueError(f"the rules give no title for the bought bonus {mode}")
    return f"«{text.split(' —')[0]}»"


def _n(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _plural(count: int, one: str, few: str, many: str) -> str:
    """Ukrainian agreement: 1 лінія, 2-4 лінії, 5+ ліній (11-14 ліній)."""
    if count % 10 == 1 and count % 100 != 11:
        word = one
    elif 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        word = few
    else:
        word = many
    return f"{count} {word}"


def _features(data: dict) -> tuple[GameConfig, set, bool, bool]:
    """(config, bonus kinds, has free spins, has Hold and Win)."""
    config = parse_initial_state(data)
    kinds = {b.get("kind") for b in data["game"]["settings"].get("bonusGames") or []}
    return config, kinds, bool(config.free_spins), "holdWin" in kinds


def reasons_without_case(data: dict) -> dict[str, str]:
    """Release checklist items no case of this slot covers, each with the reason."""
    config, _, has_fs, has_hw = _features(data)
    reasons = {"REL-4.4": "демо не дає конфігу оператора, де купівля заборонена",
               "LOC-2": "демо дає лише USD, інші валюти перевірити нема на чому"}

    def skip(ids: str, why: str) -> None:
        reasons.update(dict.fromkeys(ids.split(), why))

    if not has_fs:
        skip("REL-2.1 REL-2.2 REL-2.3", "у конфігу слота нема фріспінів")
    elif not config.retrigger:
        skip("REL-2.2", "у конфігу слота нема ретригера")
    if not (data["game"].get("gambleEnabled") and config.gamble_attempts):
        skip("REL-2.7", "подвоєння вимкнене в конфігу слота")
    if not (has_fs or has_hw):
        skip("REL-2.4 REL-2.5 REL-2.6 REL-2.6a", "у слота нема бонусів")
    if not has_hw:
        skip("REL-3.1 REL-3.2 REL-3.3 REL-3.4 REL-3.6", "у конфігу слота нема Hold and Win")
    if not config.buy:
        skip("REL-4.1 REL-4.1a REL-4.2", "у слота нема купівлі бонусу")
    if not data["game"].get("freeBetsEnabled"):
        skip("REL-7.1", "фрібети в конфігу вимкнені")
    if not config.paytable:
        skip("REL-1.1", "конфіг слота не надсилає пейтейблу: виплати перевіряються лише за правилами")
    if not ((config.ways or config.paylines) and config.grid_reels):
        skip("REL-1.2", "конфіг слота не називає ліній, шляхів чи сітки")
    return reasons


def generate_cases(slot: str, data: dict, lang: dict | None = None, files: list[str] | None = None) -> list[dict]:
    """`lang` is the slot's English texts, `files` the language codes with a translation file."""
    config, kinds, has_fs, has_hw = _features(data)
    game, lang = data["game"], lang or {}
    cur, bet = config.currency, config.bet_default
    on_one = "на одному шляху" if config.ways else "на одній лінії"
    rows: list[dict] = []
    keys: set[str] = set()

    def add(feature: str, source: str, steps: str, expected: str, priority: str = "High", precondition: str = OPEN,
            tag: str = "",
            also: str = "") -> None:
        key = f"{feature}|{source}" + (f"|{tag}" if tag else "")
        if key in keys:
            raise ValueError(f"two cases with one key: {key}")
        keys.add(key)
        number = hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]
        rows.append(dict.fromkeys(COLUMNS, "") | {
            "id": f"TC-{slot.removeprefix('slot_').upper()}-{number}", "key": key, "feature": feature,
            "requirement_source": source + also, "precondition": precondition, "steps": steps, "expected_exact": expected,
            "priority": priority, "status": "not_run", "human_verified": "no",
        })

    add("bet_limits", "initial_state betLimits.minBet; REL-1.3", "Натискати «Decrease bet», доки ставка змінюється",
        f"Найменша ставка {_n(config.bet_min)} {cur}")
    add("bet_limits", "initial_state betLimits.maxBet; REL-1.3", "Натискати «Increase bet», доки ставка змінюється",
        f"Найбільша ставка {_n(config.bet_max)} {cur}")
    add("bet_limits", "initial_state betLimits.defaultBet, step; REL-1.3a", "Відкрити гру вперше та подивитися на ставку, потім натиснути «Increase bet» один раз",
        f"Стартова ставка {_n(bet)} {cur}; кожна ставка кратна кроку {_n(config.bet_step)} {cur}", "Medium")
    add("balance", "REL-1.4", f"Записати баланс, зробити спін зі ставкою {_n(bet)} {cur}, дочекатися кінця раунду",
        "Після спіну баланс менший на ставку; після раунду більший на виграш: кінцевий = початковий - ставка + виграш")
    add("balance", "REL-1.6", "Виставити ставку, вищу за баланс, та натиснути Spin",
        "Ставка не списується; гра пояснює гравцеві чому", "Medium")
    add("balance", "REL-1.7", "Під час спіну двічі клікнути Spin, натиснути пробіл та Enter",
        "Друга ставка не створюється: у фреймах один запит spin")
    add("display", "REL-1.5", "Записати відео спіну й порівняти зупинені барабани з reveal у відповіді сервера",
        "Символи на екрані ті самі, що у відповіді сервера")

    for symbol, pays in config.paytable.items():
        name = lang.get(f"SYM_{symbol}", "")
        title = f"{symbol} ({name})" if name else symbol
        for count, pay in sorted(pays.items()):
            # A line is read by its first game symbol: a short Wild line pays as Wild only when a Scatter stops it.
            stop = f" і на барабані {count + 1} випав Scatter" if symbol == "W" and "PT_WILD_RULE" in lang and count < config.grid_reels else ""
            anywhere = symbol == "B" and "PT_BULL_BODY" in lang  # Temple of Minotaur: Bulls pay anywhere
            money = f"виграш {_n(pay * bet)} {cur} (пейтейбл {_n(pay)} × ставка {_n(bet)} {cur}, без множників)"
            if config.ways:
                money = f"за кожен шлях {money}; усього це значення × кількість шляхів із символом"
            add("paytable", f"initial_state settings.paytable.{symbol}.{count}; REL-1.1",
                f"Зіграти спіни, доки {'будь-де на полі' if anywhere else on_one} випаде {count} × {title}{stop}; ставка {_n(bet)} {cur}",
                f"{count} × {symbol}: {money}")
    missing = [symbol for symbol in config.symbols if symbol not in config.paytable]
    if config.paytable and missing:
        add("symbols", "initial_state settings.symbols; REL-1.2", f"Відкрити таблицю виплат і пограти з символами {', '.join(missing)}",
            f"Символи без рядка в пейтейблі ({', '.join(missing)}) самі за пейтейблом не платять; їхня дія та сама, що в правилах", "Medium")
    count = _plural(config.ways, "шлях", "шляхи", "шляхів") if config.ways else _plural(len(config.paylines or []), "лінію", "лінії", "ліній")
    if (config.ways or config.paylines) and config.grid_reels:  # a case with "0 lines" tests nothing
        add("lines", "initial_state settings.ways / paylines; REL-1.2", "Відкрити Menu, екран правил і таблицю виплат",
            f"Правила називають {count} та сітку з {config.grid_reels} барабанів", "Medium")

    for scatters, spins in sorted(config.free_spins.items()):
        add("free_spins", f"initial_state bonusGames.spins.{scatters}; REL-2.1", f"Отримати {scatters} скатери в одному спіні (або купити бонус)",
            f"Бонус починається: {_plural(spins, 'фріспін', 'фріспіни', 'фріспінів')}")
    for scatters, spins in sorted(config.retrigger.items()):
        add("free_spins", f"initial_state bonusGames.retrigger.{scatters}; REL-2.2", f"Під час фріспінів отримати {scatters} скатери",
            f"Лічильник фріспінів зростає на {spins}")
    if has_fs:
        add("free_spins", "REL-2.3", "Під час фріспінів порівняти множники та особливі символи з правилами",
            "Множники та особливі символи працюють так, як описано в правилах", "Medium")
    if has_fs or has_hw:
        add("bonus", "REL-2.4", "Записати ставку тригерного спіну та всі виплати бонусу",
            "Виплати бонусу рахуються від ставки раунду, що його запустив")
        add("bonus", "REL-2.5", "Порівняти лічильник виграшу бонусу з балансом після раунду",
            "Виграш накопичується без пропусків і зараховується один раз")
        add("reconnect", "REL-2.6", "Під час бонусу вимкнути мережу на комп'ютері, за 10 секунд увімкнути",
            "Бонус продовжується з того самого місця")
        add("reconnect", "REL-2.6a", "Під час бонусу перезавантажити сторінку (F5)",
            "Бонус продовжується з того самого місця; раунд не списується вдруге")
    if has_hw:
        respins = next((int(m[1]) for v in lang.values() if (m := re.search(r"You get (\d+) respins", str(v)))), None)
        begin = _plural(respins, "респін", "респіни", "респінів") if respins else "стільки респінів, скільки показує лічильник RESPINS на старті"
        back = str(respins) if respins else "стартового значення"
        end_key = next((key for key in ("PT_HW_END_2", "rules.hw.end") if key in lang), "правила Hold&Win")
        if "PT_HW_END_2" in lang:
            paid = "Кожна монета платить (своє значення + boost) × множник клітинки; виграш = усі монети плюс GRAND, якщо заповнене все поле; виплачується один раз наприкінці"
        elif "rules.hw.end" in lang:
            paid = "Виплачується один раз сума всіх значень на полі; баланс зростає рівно на неї"
        else:
            paid = "Виграш бонусу виплачений один раз, баланс зростає рівно на нього"
        for rel, steps, expected in (
            ("REL-3.1", "Запустити Hold&Win (природно або покупкою)", f"Старт: {begin}; символи тригерного спіну лишаються на місцях"),
            ("REL-3.2", "Під час Hold&Win дочекатися нового символу", f"Лічильник респінів повертається до {back}"),
            ("REL-3.6", "Дограти Hold&Win до кінця", paid),
        ):
            add("hold_and_win", f"{rel}; lang_en.json {end_key if rel == 'REL-3.6' else 'правила Hold&Win'}", steps, expected)
        add("hold_and_win", "REL-3.3", "Порівняти значення монет на екрані з таблицею при двох різних ставках",
            "Значення монет відповідають таблиці та ростуть разом зі ставкою", "Medium")
        add("hold_and_win", "REL-3.4", "Зібрати повне поле в Hold&Win (рідкісна подія)",
            "Повне поле платить головний приз із правил", "Medium")

    for mode, cost in config.buy.items():
        add("buy_bonus", f"initial_state modes.{mode}.cost; REL-4.1", f"Відкрити «Buy bonus», вибрати {_tile(mode, lang)} при ставці {_n(bet)} {cur}, записати баланс і купити",
            f"Ціна {_n(cost * bet)} {cur} ({_n(cost)} × ставка); саме на неї зменшується баланс, запускається бонус цього режиму")
    if config.buy:
        add("buy_bonus", "REL-4.1a", "Виставити ставку, при якій ціна бонусу більша за баланс", "Купити бонус не можна")
        add("buy_bonus", "REL-4.2", "Порівняти куплений бонус із природним за фреймами",
            "Куплений бонус грає за тими самими правилами", "Medium")
    for mode, top in config.buy_max_bet.items():
        if mode in config.buy and top < config.bet_max:
            add("bet_limits", f"initial_state modes.{mode}.maxBet; REL-1.3", f"Виставити ставку вище {_n(top)} {cur}, відкрити «Buy bonus» і вибрати {_tile(mode, lang)}",
                f"Бонус {_tile(mode, lang)} купується лише зі ставкою не більшою за {_n(top)} {cur}: за більшою гра купити не дає")
    for mode, cost in config.ante.items():
        add("ante", f"initial_state modes.{mode}.cost", f"Увімкнути Double Chance при ставці {_n(bet)} {cur}, записати баланс і зробити спін",
            f"Списано {_n(cost * bet)} {cur} ({_n(cost)} × ставка)")
    add("win_cap", "initial_state settings.maxMultiplier" + ("; REL-3.6" if has_hw else ""), "Відкрити правила, розділ максимального виграшу",
        f"Максимальний виграш раунду {_n(config.max_multiplier)} × ставка (при {_n(bet)} {cur}: {_n(config.max_multiplier * bet)} {cur})", "Medium")
    if game.get("gambleEnabled") and config.gamble_attempts:
        add("gamble", "initial_state gambleEnabled, gambleMaxAttempts", "Після виграшного спіну натиснути «Gamble», вибрати варіант і повторювати",
            f"Вгаданий крок подвоює суму, невгаданий обнуляє; не більше {config.gamble_attempts} кроків", also="; REL-2.7")
        add("gamble", "initial_state gambleEnabled" + ("; lang_en.json GR_5, GR_8" if "GR_5" in lang else ""), "Під час кроку Gamble натиснути забрати виграш",
            "Виграш зараховується на баланс один раз", "Medium")
    if game.get("freeBetsEnabled"):
        add("freebets", "initial_state freeBetsEnabled; REL-7.1", "Зіграти безкоштовну ставку", "Реальний баланс не списується")

    bet_change = any(re.search(r"Autoplay stops when[^.]*bet changes", str(v)) for v in lang.values())
    stop = "бонусу або зміни ставки" if bet_change else "бонусу"
    add("autoplay", "REL-5.1", "Увімкнути Autoplay на задану кількість спінів із лімітами",
        "Зроблено рівно стільки спінів; ліміти зупиняють автогру", "Medium")
    if has_fs or has_hw:
        add("autoplay", "REL-5.2; rules text", f"Увімкнути Autoplay і дочекатися {stop}", "Автогра зупиняється; бонус грається без неї", "Medium")
    add("autoplay", "REL-5.2", "Увімкнути Autoplay на більше спінів, ніж вистачить балансу",
        "Автогра зупиняється, коли балансу не вистачає на ставку; ставка не списується", "Medium", tag="balance")
    add("turbo", "REL-6.1", "Зробити спіни з увімкненим і вимкненим Turbo, порівняти фрейми відповіді", "Результат і виплати рахуються однаково, швидша лише анімація", "Medium")
    add("sound", "REL-6.2", "Вимкнути звук і перезавантажити сторінку", "Вибір звуку зберігся після перезавантаження", "Medium")
    add("history", "REL-8.1; rules text", "Зіграти 3 раунди та відкрити історію в Menu", "Кожен раунд є з тим самим id, ставкою й виграшем, що у фреймах")
    add("history", "REL-8.3", "Відкрити раунд в історії та запустити реплей, якщо він є", "Реплей показує той самий результат, що й раунд", "Medium")
    add("reconnect", "REL-8.5; rules text", "Під час спіну перезавантажити сторінку (F5)", "Раунд не губиться й не списується двічі; баланс відповідає результату сервера")
    add("reconnect", "REL-8.5", "Під час спіну вимкнути мережу на комп'ютері, за 10 секунд увімкнути",
        "Гра повертається до раунду; він не губиться й не списується двічі", tag="network")
    add("reconnect", "CS-2; force_disconnect", "Відкрити ту саму демо-сесію в другій вкладці", "Перша вкладка отримує повідомлення про відкриття в іншому вікні, ставка не дублюється", "Medium")
    for width, height, name, item in VIEWPORTS:
        add("layout", item, f"Відкрити гру у вікні {width}×{height} ({name}) та зробити спін",
            "Барабани, ставка, баланс і кнопка Spin видимі повністю, нічого не перекривається", tag=f"{width}x{height}")
    add("layout", "REL-10.3", "Пройти базовий спін у Firefox та Edge", "Гра працює так само, як у Chrome", "Medium")
    add("layout", "REL-10.4", "Під час спіну повернути телефон або змінити розмір вікна", "Раунд закінчується, кнопки та баланс видимі", "Medium")
    add("layout", "REL-10.6", "Під час спіну перемкнути вкладку на 30 секунд і повернутися", "Раунд не губиться; у фоновій вкладці звук мовчить", "Medium")
    add("layout", "REL-10.7", "Відкрити гру на сторінці оператора в iframe: увімкнути повний екран, повернути телефон, вийти назад на сайт",
        "Гра займає свій фрейм без обрізання; назад на сайт повертає без втрати балансу", "Medium")
    have = ", ".join(files) if files else "не завантажені"
    add("localisation", "Launch settings dialog; LOC-1", f"Пройти мови вибору ({', '.join(OFFERED)}); файли перекладу цього слота: {have}; відкрити правила та таблицю виплат",
        "Усі тексти перекладені, числа такі ж, як в англійській, текст не обрізаний", "Medium")
    _rule_cases(slot, lang, config, add)
    add("protocol", "CS-1", "Порівняти у фреймах кожен запит spin та round_finished з відповіддю", "Кожна подія раунду має відповідь (ACK) з тим самим номером")
    add("protocol", "CS-1a", "У DevTools сповільнити мережу так, щоб відповідь на spin прийшла пізніше за тайм-аут", "Гра повідомляє про затримку; ставка не списується двічі", "Medium")
    add("protocol", "CS-3", "Залишити сесію, доки вона не закінчиться, потім натиснути Spin", "Зрозуміле повідомлення; ставка не списана", "Medium")
    add("protocol", "CS-4", "Отримати відповідь сервера з помилкою на spin", "Баланс не змінився; гра не зависла", "Medium")
    add("rules", "RULE-1", "Порівняти числа, які гра вставляє в правила, з конфігом initial_state", "Кожне число стоїть на своєму місці та збігається з конфігом")
    add("rules", "RULE-2", "Порівняти числа, вписані в тексти правил вручну, з поведінкою гри", "Кожне таке число відповідає тому, що робить гра", "Medium")
    add("devtools", "REL-10.5", "DevTools → Application: Local Storage, Cookies; вкладка Console під час гри", "У сховищі нема секретів відкритим текстом, у консолі нема помилок", "Medium")
    add("fairness", "REL-9.1", "Записати serverSeedHash до ставки, після розкриття порахувати SHA-256 серверного сіду", "Хеш розкритого сіду дорівнює показаному до ставки", "Medium")
    return rows


def _rule_cases(slot: str, lang: dict, config: GameConfig, add: Callable[..., None]) -> None:
    """The slot's own mechanics: its rule set, only for a rules key that the slot has, in its own words."""
    bet, antes = config.bet_default, list(config.ante.values())
    values = {
        "bet": _n(bet), "cur": config.currency, "cap": _n(config.max_multiplier), "fs4": config.free_spins.get(4, "?"),
        "r3": config.retrigger.get(3, "?"), "r4": config.retrigger.get(4, "?"),
        "lux": _n(config.buy["bonus_luxury"] * bet) if "bonus_luxury" in config.buy else "?",
        "dc_cost": _n(antes[0]) if antes else "?", "dc_price": _n(antes[0] * bet) if antes else "?",
    }
    cases, words = RULE_SETS.get(slot, ((), ()))
    for feature, keys, steps, expected, priority, *tag in cases:
        if not all(key in lang for key in keys.split("+")):
            continue
        unknown = sorted({name for name in re.findall(r"\{(\w+)\}", steps + expected) if values.get(name) == "?"})
        if unknown:
            print(f"skipped {keys}: the config gives no {', '.join(unknown)}", file=sys.stderr)
            continue
        steps, expected = steps.format(**values), expected.format(**values)
        for old, new in words:
            steps, expected = steps.replace(old, new), expected.replace(old, new)
        add(feature, f"lang_en.json {keys.replace('+', ', ')}", steps, expected, priority, tag=tag[0] if tag else "")


def write_cases(rows: list[dict], out: Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return out


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print("usage: generate.py <frames.jsonl> <slot> <out.csv> [lang_en.json]", file=sys.stderr)
        return 2
    data = read_initial_data(Path(argv[0]))
    if data is None:
        print("no initial_state in the frames", file=sys.stderr)
        return 2
    lang, files = None, None
    if len(argv) == 4:
        lang = json.loads(Path(argv[3]).read_text(encoding="utf-8-sig"))
        files = sorted(path.stem[5:] for path in Path(argv[3]).parent.glob("lang_*.json"))
    rows = generate_cases(argv[1], data, lang, files)
    print(f"{write_cases(rows, Path(argv[2]))}: {len(rows)} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
