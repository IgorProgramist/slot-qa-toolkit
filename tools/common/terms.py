"""A short explanation over a term of the trade: it shows on hover or on focus, with CSS only."""

import re
from html import escape

# key: the word and its forms, separated by "|"; a key written in capitals matches capitals only.
TERMS = {
    "RTP": "частка ставок, яку гра за довгу дистанцію повертає гравцям",
    "PAR": "таблиця математика гри: ймовірності та виплати, з яких рахується RTP",
    "GDD": "опис гри: символи, виплати, правила",
    "provably fair": "гравець може перевірити за хешем, що числа раунду не підмінили після ставки",
    "seed|сід": "початкове число, з якого гра виводить випадковий результат раунду",
    "nonce": "лічильник раундів, щоб той самий seed щоразу давав інший результат",
    "хеш|хешу|хешем": "відбиток тексту: після зміни навіть однієї літери він стає іншим",
    "пейтейбл|пейтейбла|пейтейблом|пейтейблу|paytable": "таблиця виплат: скільки платить кожен символ",
    "Wild": "символ, що заміняє інші у виграшній комбінації",
    "Scatter|скатер|скатери|скатерів": "символ, який рахується будь-де на полі й зазвичай запускає бонус",
    "Hold&amp;Win|Hold&Win": "бонус, у якому монети лишаються на полі, а решта клітинок крутиться знову",
    "фріспіни|фріспінів|фріспін|фріспіна": "безкоштовні оберти в бонусі, гравець за них не платить окремо",
    "ретригер": "нові фріспіни, які випали під час бонусу",
    "Double Chance": "дорожча ставка з вищим шансом запустити бонус",
    "подвоєння|подвоєнням": "міні-гра після виграшу: вгадав, виграш подвоївся, не вгадав, згорів",
    "фрібети|фрібетів|фрібет": "подаровані ставки, які не списують баланс гравця",
    "win cap|стеля виграшу": "найбільший виграш за раунд, більше гра не заплатить",
    "bonus buy|купівля бонусу|купівлю бонусу": "гравець платить кілька десятків ставок і одразу запускає бонус",
    "WebSocket": "постійне з'єднання, яким гра обмінюється повідомленнями із сервером",
    "фрейм|фрейми|фреймів|фреймах": "одне повідомлення гри в записі обміну із сервером",
    "ACK": "відповідь сервера, що повідомлення отримане",
    "JSON": "текстовий формат даних: ключ і значення",
    "API": "адреси, якими програма просить дані в сервера",
    "Postman": "програма, яка надсилає запити на сервер і перевіряє відповіді",
    "Newman": "запуск колекцій Postman з командного рядка",
    "CI/CD": "автоматичні тести та доставка після кожної зміни коду",
    "GitHub Actions": "сервіс GitHub, який сам запускає тести після кожної зміни",
    "Playwright": "інструмент, який керує браузером замість людини",
    "DevTools": "вікно розробника в браузері: запити, помилки, консоль",
    "Charles": "програма, яка показує весь мережевий обмін пристрою",
    "Proxyman": "програма, яка показує весь мережевий обмін пристрою",
    "stage": "копія гри для перевірок перед релізом, без справжніх гравців",
    "демо": "публічна версія гри на віртуальні гроші",
    "регресія|регресії|регресійні": "повторна перевірка, що нова зміна нічого не зламала",
    "smoke": "швидка перевірка, що гра взагалі запускається",
    "пайплайн|пайплайна|пайплайні": "ланцюжок кроків, які виконуються один за одним",
    "агент|агенти|агентів": "модель ШІ з окремим завданням і правилами",
    "скіл|скіли|скілів": "готова інструкція, яку модель підключає під конкретну задачу",
    "тест-кейс|тест-кейси|тест-кейсів": "перевірка з кроками та очікуваним результатом",
    "чекліст|чекліста|чеклісти": "короткий список того, що не забути перевірити",
    "локалізація|локалізації": "переклад гри та її чисел мовою гравця",
    "SDD": "спершу опис задачі та план, потім код",
    "TDD": "спершу тест, який падає, потім код, який його проходить",
    "SDLC": "етапи роботи: вимоги, дизайн, код, перевірка",
    "скрипт|скрипти|скриптом|скриптів": "мала програма, яка сама відкриває гру, робить кроки та записує, що відповів сервер",
}
CSS = (".term{position:relative;border-bottom:1px dotted currentColor;cursor:help}"
       ".term:hover::after,.term:focus::after{content:attr(data-tip);position:absolute;left:0;top:1.6em;z-index:9;width:max-content;"
       "max-width:260px;white-space:normal;background:#1d1a17;color:#fff1d6;border:1px solid #ff5a1f;border-radius:6px;padding:6px 10px;"
       "font:13px/1.4 system-ui,sans-serif;text-transform:none;letter-spacing:0}@media print{.term{border:0}.term::after{display:none}}")
# What must stay as it is: whole links, headings, code, buttons, styles, scripts, a hint already there, and every tag.
SKIP = re.compile(r"(<a\b.*?</a>|<(h[1-6]|code|pre|button|summary|label|option|nav)\b.*?</\2>|<span class=\"term\"[^>]*>.*?</span>"
                  r"|<style\b.*?</style>|<script\b.*?</script>|<title\b.*?</title>|<svg\b.*?</svg>|<[^>]*>)", re.S)


def explain(html: str, terms: dict[str, str] = TERMS) -> str:
    """Every time a term is read in the text of the page, it gets its explanation."""
    forms = {form: tip for key, tip in terms.items() for form in key.split("|")}
    shouted = [form for form in forms if form.isupper()]
    any_case = [form for form in forms if not form.isupper()]
    either = "|".join(filter(None, [
        "|".join(map(re.escape, sorted(shouted, key=len, reverse=True))),
        "(?i:" + "|".join(map(re.escape, sorted(any_case, key=len, reverse=True))) + ")" if any_case else ""]))
    word = re.compile(rf"(?<![\w-])(?:{either})(?![\w-])")
    by_lower = {form.lower(): tip for form, tip in forms.items()}

    def hint(found: re.Match) -> str:
        return f'<span class="term" tabindex="0" data-tip="{escape(by_lower[found[0].lower()])}">{found[0]}</span>'

    out, at = [], 0
    for skipped in SKIP.finditer(html):
        out += [word.sub(hint, html[at:skipped.start()]), skipped[0]]
        at = skipped.end()
    out.append(word.sub(hint, html[at:]))
    return "".join(out)
