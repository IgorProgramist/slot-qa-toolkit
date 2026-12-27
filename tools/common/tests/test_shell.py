"""F07 T14: one look for every page, and the small markdown of our own notes turned into it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common.shell import markdown, shell  # noqa: E402


def test_a_page_has_the_shared_look_no_script_and_a_way_back() -> None:
    page = shell("Заголовок", "<p>тіло</p>", back="../START_HERE.html")

    assert page.startswith("<!DOCTYPE html>") and 'lang="uk"' in page and "<h1>Заголовок</h1>" in page
    assert "--orange" in page and "<script" not in page and 'href="../START_HERE.html"' in page


def test_the_markdown_of_our_notes() -> None:
    html = markdown("---\nname: x\n---\n# Назва\n\n## Розділ\n\nАбзац з `кодом`, **жирним** і [посиланням](a/b.md).\n"
                    "\n- раз\n- два <b>\n\n1. крок\n\n| А | Б |\n|---|---|\n| 1 | 2 |\n\n    py -3.14 x\n")

    assert "name: x" not in html
    assert "<h2>Назва</h2>" in html and "<h3>Розділ</h3>" in html
    assert "<code>кодом</code>" in html and "<strong>жирним</strong>" in html and '<a href="a/b.md">посиланням</a>' in html
    assert "<ul><li>раз</li><li>два &lt;b&gt;</li></ul>" in html and "<ol><li>крок</li></ol>" in html
    assert "<table><tr><th>А</th><th>Б</th></tr><tr><td>1</td><td>2</td></tr></table>" in html
    assert "<pre>py -3.14 x</pre>" in html


def test_a_phone_does_not_have_to_scroll_the_whole_page_sideways() -> None:
    from common.shell import STYLE

    assert "@media (max-width:700px)" in STYLE and "table{display:block;overflow-x:auto}" in STYLE
