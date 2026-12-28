"""F07 T14, F08 T5: a short explanation appears over every occurrence of a term, without any script."""

from common.terms import CSS, TERMS as REAL, explain

TERMS = {"RTP": "частка ставок, яку гра повертає гравцям", "GDD": "опис гри"}


def test_every_time_a_term_is_read_it_gets_its_explanation() -> None:
    html = explain("<p>RTP слота. Ще раз RTP.</p>", TERMS)

    assert html.count('class="term"') == 2 and 'data-tip="частка ставок, яку гра повертає гравцям"' in html
    assert html.startswith('<p><span class="term" tabindex="0"')


def test_tags_links_and_style_are_left_alone() -> None:
    page = '<style>.RTP{}</style><a href="RTP.html" title="GDD">звіт</a><script>var RTP;</script>'

    assert explain(page, TERMS) == page


def test_a_term_inside_a_link_is_not_wrapped_and_a_longer_word_is_not_a_term() -> None:
    page = '<a href="x">GDD 12 слотів</a><p>XRTPX</p>'

    assert explain(page, TERMS) == page


def test_the_explanation_shows_on_hover_and_on_focus_without_scripts() -> None:
    assert ".term:hover::after" in CSS and ".term:focus::after" in CSS and "attr(data-tip)" in CSS


def test_headings_code_buttons_and_an_existing_hint_are_left_alone() -> None:
    page = ('<h2>RTP слота</h2><h3 id="x">RTP</h3><code>RTP</code><pre>RTP</pre><button>RTP</button><summary>RTP</summary>'
            '<span class="term" tabindex="0" data-tip="своя">RTP</span>')

    assert explain(page, TERMS) == page


def test_a_second_pass_changes_nothing() -> None:
    once = explain("<p>RTP та GDD</p>", TERMS)

    assert explain(once, TERMS) == once


def test_forms_of_a_word_and_both_spellings_of_hold_and_win_match() -> None:
    html = explain("<p>Скрипт, скрипти, скриптом. Hold&amp;Win та Hold&Win. Wilds і PARAM ні.</p>")

    assert html.count('class="term"') == 5 and ">Скрипт</span>" in html and ">скриптом</span>" in html
    assert "Wilds і PARAM ні" in html


def test_about_forty_terms_one_sentence_each_and_the_two_igor_named() -> None:
    assert 35 <= len(REAL) <= 55
    assert any("provably fair" in term for term in REAL) and any(term.startswith("скрипт") for term in REAL)
    script = next(tip for term, tip in REAL.items() if term.startswith("скрипт"))
    assert "гру" in script or "гри" in script
    for term, tip in REAL.items():
        assert tip and not tip.endswith(".") and "секрет" not in tip and ", і " not in tip, term
