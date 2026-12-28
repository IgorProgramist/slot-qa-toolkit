import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ui_verdicts  # noqa: E402

HEAD = "slot,check,case_key,bug,status,fact,picture"


def test_a_measured_case_replaces_its_old_row_and_the_others_stay(tmp_path) -> None:
    table = tmp_path / "screen_verdicts.csv"
    table.write_text(HEAD + "\nslot_milk,money_format,,BUG-10,fail,old,p.png\nslot_milk,ui_cases,k1,,fail,stale,p.png\n", encoding="utf-8-sig")
    (tmp_path / "runs" / "slot_milk").mkdir(parents=True)
    (tmp_path / "runs" / "slot_milk" / "ui_cases.json").write_text(json.dumps({"slot": "slot_milk", "rows": [
        {"case_key": "k1", "status": "pass", "fact": "0.1 USD", "picture": "tools/testdata/testing/test_cases/pictures/a.png"}]}), encoding="utf-8")
    assert ui_verdicts.merge(tmp_path / "runs", table) == 1
    rows = list(csv.DictReader(table.open(encoding="utf-8-sig", newline="")))
    assert [(r["check"], r["status"], r["fact"]) for r in rows] == [("money_format", "fail", "old"), ("ui_cases", "pass", "0.1 USD")]
