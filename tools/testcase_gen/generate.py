"""Test cases of one slot, generated from its own `initial_state` config (Ukrainian text, exact numbers, a source per row).

    py -3.14 -I tools/testcase_gen/generate.py <frames.jsonl> <slot> <out.csv> [lang_en.json]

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
    "id", "title", "feature", "requirement_source", "precondition", "steps", "step_expected", "expected_exact", "priority",
    "bug_class", "status", "evidence", "human_verified", "key",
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
OPEN = "Демо слота відкрите\nСтартові вікна пройдені\nБаланс видно"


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
               "LOC-2": "кейс не розписаний; EUR та UAH з вікна Launch settings пройдені кодом на всіх 12 слотах, формат сум не звірявся"}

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


def _result(text: str) -> str:
    """One fact per line: a result that names two facts is read as two checks."""
    return "\n".join(fact[:1].upper() + fact[1:] for fact in text.split("; "))


def generate_cases(slot: str, data: dict, lang: dict | None = None, files: list[str] | None = None) -> list[dict]:
    """`lang` is the slot's English texts, `files` the language codes with a translation file."""
    config, kinds, has_fs, has_hw = _features(data)
    game, lang = data["game"], lang or {}
    cur, bet = config.currency, config.bet_default
    on_one = "на одному шляху" if config.ways else "на одній лінії"
    rows: list[dict] = []
    keys: set[str] = set()

    def add(feature: str, source: str, title: str, steps: list[tuple[str, str]], priority: str = "High", precondition: str = "",
            tag: str = "", also: str = "") -> None:
        """`steps` are (one action, what is seen after it); the last result is the verdict of the case."""
        key = f"{feature}|{source}" + (f"|{tag}" if tag else "")
        if key in keys:
            raise ValueError(f"two cases with one key: {key}")
        keys.add(key)
        number = hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]
        results = [_result(result) for _, result in steps]
        rows.append(dict.fromkeys(COLUMNS, "") | {
            "id": f"TC-{slot.removeprefix('slot_').upper()}-{number}", "key": key, "feature": feature, "title": title,
            "requirement_source": source + also, "precondition": OPEN + (f"\n{precondition}" if precondition else ""),
            "steps": "\n".join(action for action, _ in steps), "step_expected": "\n\n".join(results),
            "expected_exact": results[-1], "priority": priority, "status": "not_run", "human_verified": "no",
        })

    add("bet_limits", "initial_state betLimits.minBet; REL-1.3", f"Гравець не може поставити менше за {_n(config.bet_min)} {cur}",
        [("Натискати «Decrease bet», доки ставка змінюється", f"Найменша ставка {_n(config.bet_min)} {cur}")])
    add("bet_limits", "initial_state betLimits.maxBet; REL-1.3", f"Гравець не може поставити більше за {_n(config.bet_max)} {cur}",
        [("Натискати «Increase bet», доки ставка змінюється", f"Найбільша ставка {_n(config.bet_max)} {cur}")])
    add("bet_limits", "initial_state betLimits.defaultBet, step; REL-1.3a", "Гравець бачить стартову ставку та крок ставки з конфігу",
        [("Подивитися на ставку після першого відкриття гри", f"Стартова ставка {_n(bet)} {cur}"),
         ("Натиснути «Increase bet» один раз", f"Нова ставка кратна кроку {_n(config.bet_step)} {cur}")], "Medium")
    add("balance", "REL-1.4", "Гравець платить ставку один раз та отримує виграш на баланс",
        [("Записати баланс", "Баланс на екрані записаний"),
         (f"Зробити спін зі ставкою {_n(bet)} {cur}", "Баланс менший на ставку"),
         ("Дочекатися кінця раунду", "Кінцевий баланс = початковий - ставка + виграш")])
    add("balance", "REL-1.6", "Гравець не може крутити зі ставкою, більшою за баланс",
        [("Виставити ставку, вищу за баланс", "Ставка на екрані більша за баланс"),
         ("Натиснути Spin", "Ставка не списується; гра пояснює гравцеві чому")], "Medium")
    add("balance", "REL-1.7", "Гравець не може створити дві ставки швидкими натисканнями",
        [("Двічі клікнути Spin", "У фреймах один запит spin"),
         ("Натиснути пробіл під час того самого раунду", "У фреймах один запит spin"),
         ("Натиснути Enter під час того самого раунду", "Друга ставка не створюється; у фреймах один запит spin")])
    add("display", "REL-1.5", "Гравець бачить на барабанах той результат, що прислав сервер",
        [("Увімкнути запис екрана", "Запис іде"),
         ("Зробити спін", "Барабани зупинилися"),
         ("Порівняти зупинені барабани з reveal у відповіді сервера", "Символи на екрані ті самі, що у відповіді сервера")])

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
            add("paytable", f"initial_state settings.paytable.{symbol}.{count}; REL-1.1", f"Гравець отримує виплату за {count} × {title}",
                [(f"Зіграти спіни, доки {'будь-де на полі' if anywhere else on_one} випаде {count} × {title}{stop}", f"{count} × {symbol}: {money}")],
                precondition=f"Ставка {_n(bet)} {cur}")
    missing = [symbol for symbol in config.symbols if symbol not in config.paytable]
    if config.paytable and missing:
        add("symbols", "initial_state settings.symbols; REL-1.2", f"Символи {', '.join(missing)} не платять самі за пейтейблом",
            [("Відкрити таблицю виплат", f"Для символів {', '.join(missing)} рядка з виплатою нема"),
             (f"Зіграти спіни з символами {', '.join(missing)}",
              f"Символи без рядка в пейтейблі ({', '.join(missing)}) самі за пейтейблом не платять; їхня дія та сама, що в правилах")], "Medium")
    count = _plural(config.ways, "шлях", "шляхи", "шляхів") if config.ways else _plural(len(config.paylines or []), "лінію", "лінії", "ліній")
    if (config.ways or config.paylines) and config.grid_reels:  # a case with "0 lines" tests nothing
        add("lines", "initial_state settings.ways / paylines; REL-1.2", "Гравець читає в правилах ту саму кількість ліній та барабанів, що в конфігу",
            [("Відкрити Menu", "Меню відкрите"),
             ("Відкрити екран правил", "Екран правил відкритий"),
             ("Відкрити таблицю виплат", f"Правила називають {count} та сітку з {config.grid_reels} барабанів")], "Medium")

    for scatters, spins in sorted(config.free_spins.items()):
        add("free_spins", f"initial_state bonusGames.spins.{scatters}; REL-2.1", f"Гравець отримує фріспіни за {scatters} скатери",
            [(f"Отримати {scatters} скатери в одному спіні (або купити бонус)", f"Бонус починається: {_plural(spins, 'фріспін', 'фріспіни', 'фріспінів')}")])
    for scatters, spins in sorted(config.retrigger.items()):
        add("free_spins", f"initial_state bonusGames.retrigger.{scatters}; REL-2.2", f"Гравець отримує додаткові фріспіни за {scatters} скатери в бонусі",
            [("Запустити фріспіни", "Лічильник фріспінів на екрані"),
             (f"Під час фріспінів отримати {scatters} скатери", f"Лічильник фріспінів зростає на {spins}")])
    if has_fs:
        add("free_spins", "REL-2.3", "Множники та особливі символи фріспінів працюють за правилами",
            [("Відкрити правила фріспінів", "Правила називають множники та особливі символи"),
             ("Зіграти фріспіни", "Бонус іде"),
             ("Порівняти множники та особливі символи з правилами", "Множники та особливі символи працюють так, як описано в правилах")], "Medium")
    if has_fs or has_hw:
        add("bonus", "REL-2.4", "Виплати бонусу рахуються від ставки раунду, що його запустив",
            [("Записати ставку тригерного спіну", "Ставка записана"),
             ("Дограти бонус", "Бонус закінчився"),
             ("Порівняти всі виплати бонусу з цією ставкою", "Виплати бонусу рахуються від ставки раунду, що його запустив")])
        add("bonus", "REL-2.5", "Гравець отримує виграш бонусу на баланс один раз",
            [("Дограти бонус", "Лічильник виграшу бонусу показує суму"),
             ("Порівняти цю суму з балансом після раунду", "Виграш накопичується без пропусків; виграш зараховується один раз")])
        add("reconnect", "REL-2.6", "Гравець продовжує бонус після обриву мережі",
            [("Запустити бонус", "Бонус іде"),
             ("Вимкнути мережу на комп'ютері", "Нових запитів spin у фреймах нема"),
             ("Увімкнути мережу за 10 секунд", "Бонус продовжується з того самого місця")])
        add("reconnect", "REL-2.6a", "Гравець продовжує бонус після перезавантаження сторінки",
            [("Запустити бонус", "Бонус іде"),
             ("Під час бонусу перезавантажити сторінку (F5)", "Бонус продовжується з того самого місця; раунд не списується вдруге")])
    if has_hw:
        respins = next((int(m[1]) for v in lang.values() if (m := re.search(r"You get (\d+) respins", str(v)))), None)
        begin = _plural(respins, "респін", "респіни", "респінів") if respins else "стільки респінів, скільки показує лічильник RESPINS на старті"
        back = str(respins) if respins else "стартового значення"
        end_key = next((key for key in ("PT_HW_END_2", "rules.hw.end") if key in lang), "правила Hold&Win")
        if "PT_HW_END_2" in lang:
            paid = "Кожна монета платить (своє значення + boost) × множник клітинки; виграш = усі монети плюс GRAND, якщо заповнене все поле; виплачується один раз"
        elif "rules.hw.end" in lang:
            paid = "Виплачується один раз сума всіх значень на полі; баланс зростає рівно на неї"
        else:
            paid = "Виграш бонусу виплачений один раз; баланс зростає рівно на нього"
        launch = ("Запустити Hold&Win (природно або покупкою)", "Бонус Hold&Win почався")
        add("hold_and_win", "REL-3.1; lang_en.json правила Hold&Win", "Гравець починає Hold&Win з потрібною кількістю респінів",
            [(launch[0], f"Старт: {begin}; символи тригерного спіну лишаються на місцях")])
        add("hold_and_win", "REL-3.2; lang_en.json правила Hold&Win", "Новий символ у Hold&Win повертає лічильник респінів",
            [launch, ("Під час Hold&Win дочекатися нового символу", f"Лічильник респінів повертається до {back}")])
        add("hold_and_win", f"REL-3.6; lang_en.json {end_key}", "Гравець отримує суму Hold&Win один раз",
            [launch, ("Дограти Hold&Win до кінця", paid)])
        add("hold_and_win", "REL-3.3", "Значення монет Hold&Win ростуть разом зі ставкою",
            [("Відкрити таблицю значень монет при одній ставці", "Значення монет відповідають таблиці"),
             ("Відкрити таблицю значень монет при іншій ставці", "Значення монет ростуть разом зі ставкою")], "Medium")
        add("hold_and_win", "REL-3.4", "Гравець отримує головний приз за повне поле",
            [("Зібрати повне поле в Hold&Win (рідкісна подія)", "Повне поле платить головний приз із правил")], "Medium")

    for mode, cost in config.buy.items():
        tile, price = _tile(mode, lang), f"{_n(cost * bet)} {cur}"
        add("buy_bonus", f"initial_state modes.{mode}.cost; REL-4.1", f"Гравець купує бонус {tile} за {price}",
            [("Відкрити «Buy bonus»", "Вікно купівлі відкрите"),
             (f"Вибрати {tile} при ставці {_n(bet)} {cur}", f"Показана ціна {price}"),
             ("Записати баланс", "Баланс записаний"),
             ("Купити бонус", f"Баланс менший на {price} ({_n(cost)} × ставка); запускається бонус цього режиму")])
    if config.buy:
        add("buy_bonus", "REL-4.1a", "Гравець не може купити бонус, дорожчий за баланс",
            [("Виставити ставку, при якій ціна бонусу більша за баланс", "Ціна бонусу більша за баланс"),
             ("Спробувати купити бонус", "Купити бонус не можна")])
        add("buy_bonus", "REL-4.2", "Куплений бонус грає за правилами природного",
            [("Купити бонус", "Куплений бонус іде"),
             ("Порівняти його фрейми з природним бонусом", "Куплений бонус грає за тими самими правилами")], "Medium")
    for mode, top in config.buy_max_bet.items():
        if mode in config.buy and top < config.bet_max:
            add("bet_limits", f"initial_state modes.{mode}.maxBet; REL-1.3", f"Гравець купує {_tile(mode, lang)} лише зі ставкою до {_n(top)} {cur}",
                [(f"Виставити ставку вище {_n(top)} {cur}", f"Ставка більша за {_n(top)} {cur}"),
                 ("Відкрити «Buy bonus»", "Вікно купівлі відкрите"),
                 (f"Вибрати {_tile(mode, lang)}", f"Бонус {_tile(mode, lang)} купується лише зі ставкою не більшою за {_n(top)} {cur}: за більшою гра купити не дає")])
    for mode, cost in config.ante.items():
        add("ante", f"initial_state modes.{mode}.cost", "Гравець платить за спін з Double Chance більше",
            [(f"Увімкнути Double Chance при ставці {_n(bet)} {cur}", "Перемикач увімкнений"),
             ("Записати баланс", "Баланс записаний"),
             ("Зробити спін", f"Списано {_n(cost * bet)} {cur} ({_n(cost)} × ставка)")])
    add("win_cap", "initial_state settings.maxMultiplier" + ("; REL-3.6" if has_hw else ""), "Гравець читає в правилах максимальний виграш із конфігу",
        [("Відкрити правила", "Правила відкриті"),
         ("Відкрити розділ максимального виграшу",
          f"Максимальний виграш раунду {_n(config.max_multiplier)} × ставка (при {_n(bet)} {cur}: {_n(config.max_multiplier * bet)} {cur})")], "Medium")
    if game.get("gambleEnabled") and config.gamble_attempts:
        add("gamble", "initial_state gambleEnabled, gambleMaxAttempts", f"Гравець подвоює виграш не більше {config.gamble_attempts} разів",
            [("Отримати виграшний спін", "Кнопка «Gamble» доступна"),
             ("Натиснути «Gamble»", "Вікно подвоєння відкрите"),
             ("Вибирати варіант, доки гра пропонує", f"Вгаданий крок подвоює суму; невгаданий обнуляє; не більше {config.gamble_attempts} кроків")], also="; REL-2.7")
        add("gamble", "initial_state gambleEnabled" + ("; lang_en.json GR_5, GR_8" if "GR_5" in lang else ""), "Гравець забирає виграш із подвоєння один раз",
            [("Відкрити крок Gamble після виграшу", "Показана поточна сума"),
             ("Натиснути кнопку забрати виграш", "Виграш зараховується на баланс один раз")], "Medium")
    if game.get("freeBetsEnabled"):
        add("freebets", "initial_state freeBetsEnabled; REL-7.1", "Гравець грає безкоштовну ставку без списання з балансу",
            [("Зіграти безкоштовну ставку", "Реальний баланс не списується")])

    bet_change = any(re.search(r"Autoplay stops when[^.]*bet changes", str(v)) for v in lang.values())
    stop = "бонусу або зміни ставки" if bet_change else "бонусу"
    add("autoplay", "REL-5.1", "Гравець запускає автогру на задану кількість спінів",
        [("Задати кількість спінів із лімітами в Autoplay", "Вибрана кількість показана"),
         ("Запустити Autoplay", "Зроблено рівно стільки спінів; ліміти зупиняють автогру")], "Medium")
    if has_fs or has_hw:
        add("autoplay", "REL-5.2; rules text", f"Автогра зупиняється після {stop}",
            [("Увімкнути Autoplay", "Автогра крутить"),
             (f"Дочекатися {stop}", "Автогра зупиняється; бонус грається без неї")], "Medium")
    add("autoplay", "REL-5.2", "Автогра зупиняється, коли балансу не вистачає",
        [("Увімкнути Autoplay на більше спінів, ніж вистачить балансу", "Автогра крутить"),
         ("Дочекатися балансу, меншого за ставку", "Автогра зупиняється, коли балансу не вистачає на ставку; ставка не списується")], "Medium", tag="balance")
    add("turbo", "REL-6.1", "Turbo пришвидшує анімацію без зміни результату",
        [("Зробити спін із вимкненим Turbo", "Раунд закінчився"),
         ("Увімкнути Turbo", "Кнопка Turbo увімкнена"),
         ("Зробити спін", "Раунд закінчився швидше"),
         ("Порівняти фрейми обох відповідей", "Результат і виплати рахуються однаково; швидша лише анімація")], "Medium")
    add("sound", "REL-6.2", "Гра пам'ятає вибір звуку після перезавантаження",
        [("Вимкнути звук", "Кнопка звуку показує «вимкнено»"),
         ("Перезавантажити сторінку", "Вибір звуку зберігся після перезавантаження")], "Medium")
    add("history", "REL-8.1; rules text", "Гравець бачить в історії кожен свій раунд",
        [("Зіграти 3 раунди", "Три раунди закінчилися"),
         ("Відкрити історію в Menu", "Кожен раунд є з тим самим id, ставкою й виграшем, що у фреймах")])
    add("history", "REL-8.3", "Гравець переглядає реплей раунду з історії",
        [("Відкрити раунд в історії", "Раунд відкритий"),
         ("Запустити реплей, якщо він є", "Реплей показує той самий результат, що й раунд")], "Medium")
    add("reconnect", "REL-8.5; rules text", "Раунд переживає перезавантаження сторінки під час спіну",
        [("Зробити спін", "Запит spin пішов"),
         ("Під час спіну перезавантажити сторінку (F5)", "Раунд не губиться й не списується двічі; баланс відповідає результату сервера")])
    add("reconnect", "REL-8.5", "Раунд переживає обрив мережі під час спіну",
        [("Зробити спін", "Запит spin пішов"),
         ("Вимкнути мережу на комп'ютері під час спіну", "Другого запиту spin нема"),
         ("Увімкнути мережу за 10 секунд", "Гра повертається до раунду; він не губиться й не списується двічі")], tag="network")
    add("reconnect", "CS-2; force_disconnect", "Друга вкладка з тією самою сесією не дублює ставку",
        [("Відкрити демо в першій вкладці", "Гра готова"),
         ("Відкрити ту саму демо-сесію в другій вкладці",
          "Перша вкладка отримує повідомлення про відкриття в іншому вікні; ставка не дублюється")], "Medium")
    for width, height, name, item in VIEWPORTS:
        add("layout", item, f"Гра вміщується у вікні {width}×{height} ({name})",
            [(f"Відкрити гру у вікні {width}×{height} ({name})", "Гра відкрита"),
             ("Зробити спін", "Барабани, ставка, баланс і кнопка Spin видимі повністю; нічого не перекривається")], tag=f"{width}x{height}")
    add("layout", "REL-10.3", "Гра працює у Firefox та Edge так само, як у Chrome",
        [("Зробити базовий спін у Firefox", "Гра працює так само, як у Chrome"),
         ("Зробити базовий спін у Edge", "Гра працює так само, як у Chrome")], "Medium")
    add("layout", "REL-10.4", "Раунд переживає поворот телефону або зміну вікна під час спіну",
        [("Зробити спін", "Запит spin пішов"),
         ("Повернути телефон або змінити розмір вікна під час спіну", "Раунд закінчується; кнопки та баланс видимі")], "Medium")
    add("layout", "REL-10.6", "Раунд переживає перехід в іншу вкладку",
        [("Зробити спін", "Запит spin пішов"),
         ("Перейти в іншу вкладку на 30 секунд", "У фоновій вкладці звук мовчить"),
         ("Повернутися у вкладку гри", "Раунд не губиться")], "Medium")
    add("layout", "REL-10.7", "Гра тримає свій фрейм на сторінці оператора",
        [("Відкрити гру на сторінці оператора в iframe", "Гра займає свій фрейм"),
         ("Увімкнути повний екран", "Гра займає екран без обрізання"),
         ("Повернути телефон", "Гра займає свій фрейм без обрізання"),
         ("Вийти назад на сайт", "Сайт повертається без втрати балансу")], "Medium")
    have = ", ".join(files) if files else "не завантажені"
    add("localisation", "Launch settings dialog; LOC-1", "Гравець читає гру вибраною мовою",
        [(f"Пройти мови вибору ({', '.join(OFFERED)}); файли перекладу цього слота: {have}", "Кожна мова відкривається"),
         ("Відкрити правила", "Усі тексти правил перекладені"),
         ("Відкрити таблицю виплат", "Усі тексти перекладені; числа такі ж, як в англійській; текст не обрізаний")], "Medium")
    _rule_cases(slot, lang, config, add)
    add("protocol", "CS-1", "Сервер відповідає на кожну подію раунду",
        [("Зробити спін", "Раунд закінчився"),
         ("Порівняти у фреймах кожен запит spin та round_finished з відповіддю", "Кожна подія раунду має відповідь (ACK) з тим самим номером")])
    add("protocol", "CS-1a", "Гра повідомляє про пізню відповідь на спін",
        [("Сповільнити мережу в DevTools так, щоб відповідь прийшла пізніше за тайм-аут", "Мережа сповільнена"),
         ("Натиснути Spin", "Гра повідомляє про затримку; ставка не списується двічі")])
    add("protocol", "CS-3", "Гра не списує ставку після кінця сесії",
        [("Залишити сесію, доки вона не закінчиться", "Сесія закінчилась"),
         ("Натиснути Spin", "Зрозуміле повідомлення; ставка не списана")], "Medium")
    add("protocol", "CS-4", "Помилка сервера на спін не забирає гроші",
        [("Натиснути Spin при відповіді сервера з помилкою", "Баланс не змінився; гра не зависла")], "Medium")
    add("rules", "RULE-1", "Числа, які гра вставляє в правила, збігаються з конфігом",
        [("Відкрити правила", "Правила з числами на екрані"),
         ("Порівняти кожне вставлене число з конфігом initial_state", "Кожне число стоїть на своєму місці та збігається з конфігом")])
    add("rules", "RULE-2", "Числа, вписані в правила вручну, відповідають поведінці гри",
        [("Виписати числа з текстів правил, вписані вручну", "Список чисел готовий"),
         ("Порівняти кожне з поведінкою гри", "Кожне таке число відповідає тому, що робить гра")], "Medium")
    add("devtools", "REL-10.5", "Гра не показує секретів у браузері",
        [("Відкрити DevTools → Application → Local Storage", "У сховищі нема секретів відкритим текстом"),
         ("Відкрити Cookies", "У cookies нема секретів відкритим текстом"),
         ("Відкрити Console під час гри", "У консолі нема помилок")], "Medium")
    add("fairness", "REL-9.1", "Гравець може перевірити чесність раунду за хешем",
        [("Записати serverSeedHash до ставки", "Хеш записаний"),
         ("Дочекатися розкриття серверного сіду", "Сід показаний"),
         ("Порахувати SHA-256 розкритого сіду", "Хеш розкритого сіду дорівнює показаному до ставки")])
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
    for feature, keys, title, steps, priority, *tag in cases:
        if not all(key in lang for key in keys.split("+")):
            print(f"skipped {keys}: the rules hold no key {', '.join(k for k in keys.split('+') if k not in lang)}", file=sys.stderr)
            continue
        texts = title + " ".join(action + " " + result for action, result in steps)
        unknown = sorted({name for name in re.findall(r"\{(\w+)\}", texts) if values.get(name) == "?"})
        if unknown:
            print(f"skipped {keys}: the config gives no {', '.join(unknown)}", file=sys.stderr)
            continue

        def own(text: str) -> str:
            text = text.format(**values)
            for old, new in words:
                text = text.replace(old, new)
            return text

        add(feature, f"lang_en.json {keys.replace('+', ', ')}", own(title), [(own(action), own(result)) for action, result in steps], priority,
            tag=tag[0] if tag else "")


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
