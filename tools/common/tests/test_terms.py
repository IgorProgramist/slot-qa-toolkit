"""F07 T14: a short explanation appears over a term, without any script."""

from common.terms import CSS, explain

TERMS = {"RTP": "частка ставок, яку гра повертає гравцям", "GDD": "опис гри"}


def test_the_first_time_a_term_is_read_it_gets_its_explanation() -> None:
    html = explain("<p>RTP слота. Ще раз RTP.</p>", TERMS)

    assert html.count('class="term"') == 1 and 'data-tip="частка ставок, яку гра повертає гравцям"' in html
    assert html.startswith('<p><span class="term" tabindex="0"')


def test_tags_links_and_style_are_left_alone() -> None:
    page = '<style>.RTP{}</style><a href="RTP.html" title="GDD">звіт</a><script>var RTP;</script>'

    assert explain(page, TERMS) == page


def test_a_term_inside_a_link_is_not_wrapped_and_a_longer_word_is_not_a_term() -> None:
    page = '<a href="x">GDD 12 слотів</a><p>XRTPX</p>'

    assert explain(page, TERMS) == page


def test_the_explanation_shows_on_hover_and_on_focus_without_scripts() -> None:
    assert ".term:hover::after" in CSS and ".term:focus::after" in CSS and "attr(data-tip)" in CSS
