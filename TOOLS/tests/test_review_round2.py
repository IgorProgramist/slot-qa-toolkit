"""Second Sonnet review: what a reader of the sent files would see broken."""

import json
from pathlib import Path

from gdd_build import build
from report_build import full

BASE = Path(__file__).resolve().parents[2]
REPORTS = BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "reports"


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
    base = tmp_path / "05_TESTING" / "real_samples"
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


def test_hand_written_bonus_numbers_match_the_recordings():
    captures = sorted((BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence/slot_glifo_lighthouse").glob("*/frames.jsonl"))
    stats = full._bonus_stats([p for p in captures if p.stat().st_size and full._spins(p)])
    said = f"{stats['bonus_bad']} з {stats['bonuses']}"
    for path in (REPORTS / "report_content.json", REPORTS / "QA_pipeline.html", BASE / "06_DEPLOYMENT/A1_vacancy_answer_DRAFT.md"):
        assert said in path.read_text(encoding="utf-8"), (path.name, said)


def test_the_bug_count_is_the_same_everywhere():
    count = len(json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))["bugs"])
    cv = (BASE / "06_DEPLOYMENT/cv/CV_Ihor_Kolodka_QA_v2.md").read_text(encoding="utf-8")
    assert f"Оформив {count} багів" in cv
    pipeline = (REPORTS / "QA_pipeline.html").read_text(encoding="utf-8")
    ids = [bug["id"] for bug in json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))["bugs"]]
    assert not [bug for bug in ids if bug not in pipeline]


def test_on_a_narrow_screen_the_menu_scrolls_away():
    page = build.render([], {"intro": [], "slots": {}})
    assert "@media(max-width:700px){nav{position:static}}" in page


def test_the_formula_of_a_wrong_win_is_in_the_language_of_the_report():
    note = "paytable 0.6 x bet 0.5 x 11 (2 ways on the board, wild multipliers summed per way)"
    said = full._readable(note)
    assert said == "виплата 0.6 × ставка 0.5 × 11 (способів на полі: 2, множники Wild додаються в кожному способі)"
    assert full._readable("paytable 0.6 x bet 0.5") == "виплата 0.6 × ставка 0.5"
    assert full._readable("something else") == "something else"


def test_the_file_to_send_holds_the_answer_of_the_draft():
    draft = (BASE / "06_DEPLOYMENT/A1_vacancy_answer_DRAFT.md").read_text(encoding="utf-8")
    answer = draft.split("## Відповідь\n", 1)[1].split("\n## ", 1)[0].strip()
    assert (BASE / "06_DEPLOYMENT/A1_answer_uk.txt").read_text(encoding="utf-8").strip() == answer
