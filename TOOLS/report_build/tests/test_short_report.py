"""SHORTREP and PAGE1: the report a lead reads in a minute, built from the same content file as the full one."""

import json
from pathlib import Path

import pytest
from PIL import Image
from report_build import short
from report_build.pdf import build_pdf, pdf_pages, pdf_text

BASE = Path(__file__).resolve().parents[3]
CONTENT = BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports/report_content.json"


def _content(tmp_path: Path) -> dict:
    Image.new("RGB", (2, 2)).save(tmp_path / "shot.png")
    bugs = [{"id": "BUG-01", "severity": "Low", "title": "Small one"},
            {"id": "BUG-02", "severity": "High (money)", "title": "Big one"}]
    return {"title": "Report", "bugs": bugs, "questions": ["First?", "Second?"],
            "short": {"top": [{"id": "BUG-02", "line": "Pays more than the rules say."}], "picture": "shot.png",
                      "questions": ["Sec"], "cards": {"BUG-01": "https://trello.com/c/a", "BUG-02": "https://trello.com/c/b"},
                      "rounds": {"BUG-02": "01ABC"}, "notes": ["Full report attached."]}}


def test_the_first_page_holds_the_top_bugs_the_picture_and_the_chosen_questions(tmp_path) -> None:
    html = short.build_short(_content(tmp_path), tmp_path, tmp_path / "s.html").read_text(encoding="utf-8")

    head = html.split('id="all"')[0]
    assert "BUG-02" in head and "Pays more than the rules say." in head and "data:image/" in head
    assert "Second?" in head and "First?" not in html and "BUG-01" not in head


def test_every_bug_is_listed_with_its_card_high_first_and_its_round(tmp_path) -> None:
    listed = short.build_short(_content(tmp_path), tmp_path, tmp_path / "s.html").read_text(encoding="utf-8").split('id="all"')[1]

    assert listed.index("Big one") < listed.index("Small one")
    assert 'href="https://trello.com/c/a"' in listed and "01ABC" in listed and "Full report attached." in listed


@pytest.mark.parametrize("broken", ["top", "cards", "picture"])
def test_a_gap_stops_the_build(tmp_path, broken) -> None:
    content = _content(tmp_path)
    if broken == "top":
        content["short"]["top"][0]["id"] = "BUG-99"
    elif broken == "cards":
        del content["short"]["cards"]["BUG-01"]
    else:
        content["short"]["picture"] = "absent.png"

    with pytest.raises((KeyError, FileNotFoundError)):
        short.build_short(content, tmp_path, tmp_path / "s.html")


def test_the_real_short_report_is_at_most_three_pages_and_names_every_bug(tmp_path) -> None:
    content = json.loads(CONTENT.read_text(encoding="utf-8"))

    pdf = build_pdf(short.build_short(content, BASE, tmp_path / "s.html"), tmp_path / "s.pdf")

    text = pdf_text(pdf)
    assert pdf_pages(pdf) <= 3 and "{" not in text
    assert all(bug["id"] in text for bug in content["bugs"])


def test_the_picture_says_what_it_shows(tmp_path) -> None:
    content = _content(tmp_path)
    content["short"]["caption"] = "Paid 1.00 where reading A gives 0.50."

    page = short.build_short(content, tmp_path, tmp_path / "s.html").read_text(encoding="utf-8")

    assert "Paid 1.00 where reading A gives 0.50." in page.split("data:image/")[1]

