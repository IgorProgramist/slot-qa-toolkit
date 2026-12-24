"""F02 Task 7: the slots of each bug, from the checks and the screen verdicts."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bug_slots  # noqa: E402
import kit  # noqa: E402
import screen_verdicts  # noqa: E402
from screen_verdicts import Verdict  # noqa: E402


def _row(slot: str, bug: str, status: str = "fail", check: str = "check_x") -> dict:
    return {"slot": slot, "check": check, "bug": bug, "status": status}


def test_the_slots_of_a_bug_are_its_failing_slots_each_once() -> None:
    results = [_row("slot_b", "BUG-02"), _row("slot_a", "BUG-02"), _row("slot_c", "BUG-02", "pass")]
    verdicts = [Verdict("slot_a", "multiplier_display", "", "BUG-02", "fail", "x", "p.png"),
                Verdict("slot_d", "sound_window", "", "BUG-07", "pass", "x", "p.png")]

    assert bug_slots.matrix(results, verdicts) == {"BUG-02": ["slot_a", "slot_b"]}


def test_two_bugs_in_one_check_and_a_finding_without_a_number() -> None:
    results = [_row("slot_a", "BUG-01, BUG-08", check="check_files_missing"), _row("slot_a", "NEW", check="check_lang_keys"),
               _row("slot_b", "generic", check="check_balance_chain"), _row("slot_c", "", check="check_y")]

    assert bug_slots.matrix(results, []) == {"BUG-01": ["slot_a"], "BUG-08": ["slot_a"], "NEW:check_balance_chain": ["slot_b"],
                                             "NEW:check_lang_keys": ["slot_a"], "NEW:check_y": ["slot_c"]}


def test_the_table_is_written_one_row_per_bug(tmp_path) -> None:
    out = bug_slots.write({"BUG-02": ["slot_a", "slot_b"]}, tmp_path / "bug_slots.csv")

    assert out.read_text(encoding="utf-8-sig").splitlines() == ["bug,slots,count", "BUG-02,slot_a slot_b,2"]


def test_the_report_names_the_slots_of_every_bug_as_the_matrix_does() -> None:
    content = json.loads((kit.BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports/report_content.json").read_text(encoding="utf-8"))
    with (bug_slots.FOLDER / "results.csv").open(encoding="utf-8-sig", newline="") as handle:
        found = bug_slots.matrix(list(csv.DictReader(handle)), screen_verdicts.load())

    assert {bug["id"]: bug.get("slots") for bug in content["bugs"]} == {bug["id"]: found[bug["id"]] for bug in content["bugs"]}
