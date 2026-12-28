"""Second Sonnet review: what a reader of the sent files would see broken."""

import json
from pathlib import Path

from gdd_build import build
from report_build import full

BASE = Path(__file__).resolve().parents[2]
REPORTS = BASE / "tools/testdata/deployment" / "report" / "reports"


def test_a_severity_with_a_comma_keeps_its_bracket_in_the_summary_list():
    assert full._short_severity("Low (що бачить гравець замість них, ще не перевірено)") == "Low"
    assert full._short_severity("High (виплата)") == "High"
    assert full._short_severity("Medium") == "Medium"


def test_the_checklist_keeps_the_legend_written_above_its_table(tmp_path):
    path = tmp_path / "c.md"
    path.write_text("# Title\n\nКолонки: «—» означає «не проходилось».\n\n| ID | Milk |\n|---|---|\n| REL-1 | — |\n", encoding="utf-8")
    html = full._checklist(path)
    assert "не проходилось" in html and html.index("не проходилось") < html.index("REL-1")


def test_the_gdd_can_be_read_without_scripts():
    page = build.render([], {"intro": [], "slots": {}})
    assert page.count("section{display:none}") == page.count(".js section{display:none}") == 1
    assert "classList.add('js')" in page


def test_the_gdd_is_not_published_with_a_secret_in_it(tmp_path, monkeypatch):
    base = tmp_path / "tools/testdata/testing" / "real_samples"
    base.mkdir(parents=True)
    (base / "slot_inventory.csv").write_text("slot\n", encoding="utf-8")
    (tmp_path / "report_content.json").write_text('{"bugs": []}', encoding="utf-8")
    # A made-up value in the shape of a session parameter.
    intro = "https://x/?ses" + "sion=abcdef0123456789abcdef0123456789"
    (tmp_path / "content.json").write_text(json.dumps({"intro": [intro], "slots": {}}), encoding="utf-8")
    for name, value in (("BASE", tmp_path), ("REPORTS", tmp_path), ("CONTENT", tmp_path / "content.json"), ("OUT", tmp_path / "gdd.html")):
        monkeypatch.setattr(build, name, value)
    assert build.main() == 3
    assert not (tmp_path / "gdd.html").exists()






def test_on_a_narrow_screen_the_menu_scrolls_away():
    page = build.render([], {"intro": [], "slots": {}})
    assert "@media(max-width:700px){nav{position:static}}" in page


def test_the_formula_of_a_wrong_win_is_in_the_language_of_the_report():
    note = "paytable 0.6 x bet 0.5 x 11 (2 ways on the board, wild multipliers summed per way)"
    said = full._readable(note)
    assert said == "виплата 0.6 × ставка 0.5 × 11 (способів на полі: 2, множники Wild додаються в кожному способі)"
    assert full._readable("paytable 0.6 x bet 0.5") == "виплата 0.6 × ставка 0.5"
    assert full._readable("something else") == "something else"
