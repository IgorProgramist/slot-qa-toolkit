"""F08 T9: CHECKLISTS.html, one general tab by topic and one tab per slot, from the recorded checks and screen verdicts."""

import json
import re
from pathlib import Path

from qa_tools import checklist12

BASE = Path(__file__).resolve().parents[3]
CONTENT = json.loads((BASE / "tools/testdata/deployment/report/reports/report_content.json").read_text(encoding="utf-8"))
PAGE = checklist12.checklists(CONTENT)
BUGS = {bug["id"] for bug in CONTENT["bugs"]}


def _tab(name: str) -> str:
    return PAGE.split(f'<section id="{name}"')[1].split("</section>")[0]


def test_thirteen_tabs_and_one_line_on_the_difference_from_test_cases() -> None:
    assert len(re.findall(r'<button class="tab[^"]*" data-tab="', PAGE)) == 13
    assert "Чекліст каже, що не забути перевірити" in PAGE and "тест-кейс" in PAGE


def test_the_general_tab_goes_by_topic_without_statuses() -> None:
    general = _tab("general")

    for topic in ("Старт і файли", "Ставка", "Бонус і купівля", "Мови", "Екран", "Зв’язок", "Історія", "Звук"):
        assert f"<h3>{topic}</h3>" in general, topic
    assert "пройшло" not in general


def test_every_slot_tab_counts_its_lines_and_every_line_has_a_status() -> None:
    for slot in checklist12.slot_names():
        tab = _tab(slot)
        counted = re.search(r"пройшло: (\d+) · не пройшло: (\d+) · не перевірено: (\d+) · не стосується: (\d+)", tab)
        rows = re.findall(r'<tr class="(pass|fail|none|skip)">', tab)

        assert counted, slot
        assert [int(n) for n in counted.groups()] == [rows.count(k) for k in ("pass", "fail", "none", "skip")], slot


def test_a_line_nobody_observed_says_so_and_a_verdict_names_its_file() -> None:
    rows = [row for slot in checklist12.slot_names() for row in re.findall(r'<tr class="(\w+)">(.*?)</tr>', _tab(slot))]

    assert all("не перевірено" in cells for kind, cells in rows if kind == "none")
    assert not [cells for kind, cells in rows if kind in ("pass", "fail") and "<code>" not in cells]


def test_a_failed_line_links_a_filed_bug_or_says_there_is_none() -> None:
    for slot in checklist12.slot_names():
        for cells in re.findall(r'<tr class="fail">(.*?)</tr>', _tab(slot)):
            named = set(re.findall(r">(BUG-\d\d)</a>", cells))
            assert named <= BUGS and (named or "бага не заведено" in cells or "питання команді" in cells), (slot, cells[:120])


def test_a_withdrawn_bug_is_neither_named_nor_counted() -> None:
    content = {**CONTENT, "bugs": [bug for bug in CONTENT["bugs"] if bug["id"] not in ("BUG-24", "BUG-27")]}

    page = checklist12.checklists(content)

    assert "BUG-24" not in page and "BUG-27" not in page and "питання команді" in page
