"""The main rules mined from every paytable: one source (content_uk.json), shown on the GDD page and as a CSV."""

import csv
import json

from gdd_build import build

CONTENT = json.loads(build.CONTENT.read_text(encoding="utf-8"))
EVERY_GAME = {"Виплати", "Відновлення", "Стеля виграшу"}


def test_all_12_slots_have_their_main_rules() -> None:
    assert len(CONTENT["slots"]) == 12
    for slot, own in CONTENT["slots"].items():
        topics = [topic for topic, _ in own.get("main_rules", [])]
        assert EVERY_GAME <= set(topics), slot
        assert len(topics) == len(set(topics)), slot


def test_the_csv_holds_one_line_per_rule(tmp_path) -> None:
    out = build.write_rules_csv(CONTENT, tmp_path / "main_rules.csv")

    with out.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0].keys() == {"slot", "topic", "rule"}
    assert len(rows) == sum(len(own["main_rules"]) for own in CONTENT["slots"].values())


def test_the_game_tab_shows_the_rules() -> None:
    html = build.rules_block({"main_rules": [["Wild", "Замінює <все>"]]})

    assert "Головні правила з пейтейбла" in html and "Замінює &lt;все&gt;" in html
    assert build.rules_block({}) == ""
