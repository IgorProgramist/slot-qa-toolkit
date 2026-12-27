"""A short explanation over a term of the trade: it shows on hover or on focus, with CSS only."""

import re
from html import escape

TERMS = {
    "RTP": "частка ставок, яку гра за довгу дистанцію повертає гравцям",
    "PAR": "таблиця математика гри: ймовірності та виплати, з яких рахується RTP",
    "GDD": "опис гри: символи, виплати, правила",
    "Wild": "символ, що заміняє інші у виграшній комбінації",
    "Hold&amp;Win": "бонус, у якому монети лишаються на полі, а решта клітинок крутиться знову",
    "provably fair": "гравець може перевірити за хешем, що seed не підмінили після ставки",
}
CSS = (".term{position:relative;border-bottom:1px dotted currentColor;cursor:help}"
       ".term:hover::after,.term:focus::after{content:attr(data-tip);position:absolute;left:0;top:1.6em;z-index:9;width:max-content;"
       "max-width:260px;white-space:normal;background:#1d1a17;color:#fff1d6;border:1px solid #ff5a1f;border-radius:6px;padding:6px 10px;"
       "font:13px/1.4 system-ui,sans-serif;text-transform:none;letter-spacing:0}@media print{.term{border:0}.term::after{display:none}}")
# What must stay as it is: whole links, styles and scripts, and every tag with its attributes.
SKIP = re.compile(r"(<a\b.*?</a>|<style\b.*?</style>|<script\b.*?</script>|<title\b.*?</title>|<svg\b.*?</svg>|<[^>]*>)", re.S)


def explain(html: str, terms: dict[str, str] = TERMS) -> str:
    """The first time each term is read in the text of the page, it gets its explanation."""
    parts = SKIP.split(html)
    for term, tip in terms.items():
        word = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)")
        for index in range(0, len(parts), 2):  # even parts are text
            span = f'<span class="term" tabindex="0" data-tip="{escape(tip)}">{term}</span>'
            parts[index], done = word.subn(lambda _: span, parts[index], count=1)
            if done:
                parts[index:index + 1] = SKIP.split(parts[index])  # the new span is a tag now, not text to wrap again
                break
    return "".join(parts)
