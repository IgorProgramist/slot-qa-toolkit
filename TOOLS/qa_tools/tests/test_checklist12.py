import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BASE / "TOOLS/qa_tools"))

import checklist12  # noqa: E402


def test_a_cell_passes_only_on_a_match_and_a_mismatch_names_its_bug() -> None:
    assert checklist12.cell(Counter({("RJ-3", "match"): 5}), ["RJ-3"], {}) == "pass"
    assert checklist12.cell(Counter({("RJ-3", "not_observed"): 5}), ["RJ-3"], {}) == "—"
    assert checklist12.cell(Counter(), ["RJ-3"], {}) == "—"
    assert checklist12.cell(Counter({("WIN", "match"): 9, ("WIN", "mismatch"): 1}), ["WIN"], {"WIN": "BUG-02"}) == "fail (BUG-02)"
    assert checklist12.cell(Counter({("WIN", "mismatch"): 1}), ["WIN"], {}) == "fail (бага ще нема)"


def test_a_row_passes_only_when_every_one_of_its_rules_matched() -> None:
    assert checklist12.cell(Counter({("RJ-5a", "match"): 3}), ["RJ-5a", "RJ-5b"], {}) == "—"


def test_an_overlap_bug_on_a_slot_is_not_a_pass() -> None:
    lines = checklist12.build().splitlines()
    slots = [name.strip() for name in next(x for x in lines if x.startswith("| Перевірка")).strip("| ").split("|")][1:]
    overlap = next(x for x in lines if x.startswith("| REL-10.1")).strip("| ").split("|")[1:]
    assert "BUG-19" in overlap[slots.index("christmas_coin")]


def test_the_table_has_every_slot_and_no_unfiled_failure() -> None:
    text = checklist12.build()
    header = next(line for line in text.splitlines() if line.startswith("| Перевірка"))
    assert header.count("|") == 14  # the name of the check and twelve slots
    assert "бага ще нема" not in text
    rows = [line for line in text.splitlines() if line.startswith("| REL") or line.startswith("| CS")]
    assert len(rows) >= 8
