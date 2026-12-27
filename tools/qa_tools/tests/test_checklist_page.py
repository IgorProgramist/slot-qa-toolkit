"""F07 T15: the checklist as a page for a release call: GO / NO-GO per slot with the build and the date."""

from qa_tools.checklist12 import page, verdicts

TABLE = "# Релізний чекліст\n\nПояснення.\n\n| Перевірка | milk | glifo |\n|---|---|---|\n| REL-1.1 Виграші | pass | fail (BUG-02) |\n"
CONTENT = {"bugs": [{"id": "BUG-02", "severity": "High (виплата)", "slots": ["slot_glifo"]},
                    {"id": "BUG-09", "severity": "Low", "slots": ["slot_milk"]}]}
BUILDS = {"slot_milk": ("3 build 17", "2026-12-25"), "slot_glifo": ("2 build 4", "2026-12-23")}


def test_an_open_high_bug_is_no_go_and_nothing_else_is() -> None:
    assert verdicts(CONTENT, ["slot_milk", "slot_glifo"]) == {"slot_milk": ("GO", []), "slot_glifo": ("NO-GO", ["BUG-02"])}


def test_the_page_says_the_verdict_the_build_and_the_date_of_every_slot() -> None:
    html = page(TABLE, CONTENT, BUILDS)

    for text in ("<td>NO-GO (BUG-02)</td>", "<td>GO</td>", "3 build 17", "2026-12-23", "fail (BUG-02)",
                 'href="ATATA_QA_report_uk.html#bugs"', "size: A4 landscape", "Відкритий High"):
        assert text in html, text
    assert html.index("Рішення про реліз") < html.index("REL-1.1")


def test_a_slot_without_a_recording_says_so() -> None:
    assert "нема запису" in page(TABLE, CONTENT, {"slot_milk": BUILDS["slot_milk"]})


def test_no_go_is_never_said_without_something_to_judge() -> None:
    no_record = page(TABLE, CONTENT, {"slot_glifo": BUILDS["slot_glifo"]})
    assert "<td>HOLD</td>" in no_record and "<td>GO</td>" not in no_record

    unfiled = page(TABLE.replace("| pass |", "| fail (бага ще нема) |"), CONTENT, BUILDS)
    assert "<td>HOLD</td>" in unfiled and "<td>GO</td>" not in unfiled and "HOLD: " in unfiled


def test_a_build_without_a_number_is_not_called_none() -> None:
    from qa_tools.checklist12 import version

    assert version({"version": "1.0.0", "build": None}) == "1.0.0" and version({"version": "2", "build": 4}) == "2 build 4"


def test_the_release_call_is_read_slot_by_slot_without_sideways_scrolling() -> None:
    html = page(TABLE, CONTENT, BUILDS)
    call = html.split("</table>")[0]

    assert "<th>Слот</th>" in call
    assert "<tr><td>glifo</td><td>NO-GO (BUG-02)</td><td>2 build 4</td><td>2026-12-23</td></tr>" in call
