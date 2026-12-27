import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BASE / "tools/qa_tools"))

import checklist12  # noqa: E402


def test_a_cell_passes_only_on_a_match_and_a_mismatch_names_its_bug() -> None:
    assert checklist12.cell(Counter({("RJ-3", "match"): 5}), ["RJ-3"], {}) == "pass"
    assert checklist12.cell(Counter({("RJ-3", "not_observed"): 5}), ["RJ-3"], {}).startswith("— (")
    assert checklist12.cell(Counter(), ["RJ-3"], {}, "причина") == "— (причина)"
    assert checklist12.cell(Counter({("WIN", "match"): 9, ("WIN", "mismatch"): 1}), ["WIN"], {"WIN": "BUG-02"}) == "fail (BUG-02)"
    assert checklist12.cell(Counter({("WIN", "mismatch"): 1}), ["WIN"], {}) == "fail (бага ще нема)"


def test_a_row_passes_only_when_every_one_of_its_rules_matched() -> None:
    assert checklist12.cell(Counter({("RJ-5a", "match"): 3}), ["RJ-5a", "RJ-5b"], {}).startswith("— (")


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


def _row(text: str, row_id: str) -> dict[str, str]:
    lines = text.splitlines()
    slots = [name.strip() for name in next(x for x in lines if x.startswith("| Перевірка")).strip("| ").split("|")][1:]
    cells = [c.strip() for c in next(x for x in lines if x.startswith(f"| {row_id} ")).strip("| ").split("|")][1:]
    return dict(zip(slots, cells, strict=True))


def test_the_screen_rows_take_their_bugs_from_the_bug_record() -> None:
    bugs = [{"id": "BUG-99", "checklist": ["REL-10.1"], "slots": ["slot_milk"]}]

    row = _row(checklist12.build({"bugs": bugs}), "REL-10.1")

    assert row["milk"] == "fail (BUG-99)" and "BUG-" not in row["glifo"]


def test_a_bug_without_slots_is_not_every_slot() -> None:
    row = _row(checklist12.build({"bugs": [{"id": "BUG-99", "checklist": ["REL-10.2"], "slots": []}]}), "REL-10.2")

    assert not any("BUG-99" in cell for cell in row.values())


def test_a_recording_that_cannot_be_judged_is_named(monkeypatch) -> None:
    def broken(frames):
        raise ValueError("cut recording")

    monkeypatch.setattr(checklist12, "analyse", broken)

    text = checklist12.build({"bugs": []})

    assert "не прочитано" in text and "slot_milk/" in text and "cut recording" not in text  # words, not the program's error


def test_the_newest_screen_matrix_is_read(tmp_path) -> None:
    for day in ("2026-12-25", "2026-12-27"):
        (tmp_path / f"ui_matrix_{day}").mkdir()

    assert checklist12.newest_matrix(tmp_path).name == "ui_matrix_2026-12-27"


def test_the_record_names_the_screen_bugs() -> None:
    row = _row(checklist12.build(), "REL-10.1")

    assert "BUG-19" in row["milk"] and "BUG-20" in row["joker_coin2"]
