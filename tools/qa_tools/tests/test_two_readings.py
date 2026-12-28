import json
import sys
from decimal import Decimal
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
for folder in ("tools", "tools/qa_tools", "tools/report_build"):
    sys.path.insert(0, str(BASE / folder))

import two_readings  # noqa: E402
from full import _bonus_stats, _captures  # noqa: E402

CONTENT = json.loads((BASE / "tools/testdata/deployment/report/reports/report_content.json").read_text(encoding="utf-8"))
[LIGHTHOUSE] = [slot for slot in CONTENT["slots"] if slot["slug"] == "slot_glifo_lighthouse"]


def test_reading_a_gives_the_numbers_the_report_publishes() -> None:
    captures = _captures(LIGHTHOUSE["captures"], BASE)
    rows = two_readings.rows(captures)
    stats = _bonus_stats(captures)
    assert len(rows) == stats["bonuses"]
    assert sum(row.over_a > 0 for row in rows) == stats["bonus_bad"]
    assert sum((row.over_a for row in rows), Decimal(0)) == Decimal(str(stats["overpaid"]))


def test_reading_b_explains_every_recorded_bonus_of_both_glifo_games() -> None:
    captures = two_readings.glifo_captures()
    rows = two_readings.rows(captures)
    assert {path.parent.parent.name for path in captures} == {"slot_glifo", "slot_glifo_lighthouse"}
    assert rows and all(row.paid == row.expected_b for row in rows)


def test_each_bonus_says_what_both_readings_expect() -> None:
    rows = two_readings.rows(_captures(LIGHTHOUSE["captures"], BASE))
    # an underpaid step only widens the gap between what was paid and reading A
    assert all(row.expected_b >= row.expected_a and row.over_a >= row.paid - row.expected_a for row in rows)
    text = two_readings.table(rows)
    assert "Прочитання А" in text and "Прочитання Б" in text and text.count("\n| ") == len(rows) + 1
