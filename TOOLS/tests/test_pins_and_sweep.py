"""Behaviour the tests did not pin (a changed line would have lived), and the age of the proofread texts."""

import subprocess

import run_tests
from gdd_build import build as gdd
from locale_check import all_slots
from spin_stats import stats
from testcase_gen import generate


def test_the_line_multiplier_is_the_one_most_answers_hold(tmp_path) -> None:
    (tmp_path / "f.jsonl").write_text('lineMultiplier":2 lineMultiplier":2 lineMultiplier":9', encoding="utf-8")
    assert gdd._line_factor([tmp_path / "f.jsonl"]) == 2.0


def test_the_last_count_of_a_runner_is_the_total(capsys) -> None:
    outputs = iter(["1 passed\n5 passed", "pass 1\npass 7", "2 passed\n9 passed"])
    assert run_tests.main(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, next(outputs), "")) == 0
    assert "totals: pytest 5 | node 7 | playwright 9" in capsys.readouterr().out


def test_a_part_of_a_spin_is_a_whole_spin_more() -> None:
    assert stats.spins_needed(1.0, 6.0) == 1068  # (100 * 1.96 / 6) squared is 1067.1


def test_a_buy_that_takes_the_top_bet_has_no_limit_case() -> None:
    from inventory import read_initial_data
    from common.config import parse_initial_state
    from pathlib import Path

    base = Path(__file__).resolve().parents[2]
    runs = sorted((base / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence" / "slot_milk").glob("*/frames.jsonl"))
    data = next(found for path in reversed(runs) if path.stat().st_size and (found := read_initial_data(path)))
    mode = next(iter(parse_initial_state(data).buy))
    top = data["game"]["betLimits"]["maxBet"]
    for limit, expected in ((top, 0), (top - 1, 1)):
        for spec in data["game"]["modes"]:
            spec["maxBet"] = limit if spec["name"] == mode else top
        rows = generate.generate_cases("slot_milk", data)
        assert sum(row["feature"] == "bet_limits" and "modes." in row["requirement_source"] for row in rows) == expected


def test_refetch_reads_a_text_that_is_already_there(tmp_path) -> None:
    (tmp_path / "lang_es.json").write_text('{"a": "old"}', encoding="utf-8")
    calls = []

    def get(url):
        calls.append(url)
        return 200, b'{"a": "new"}'

    assert all_slots.fetch("host/", ["es"], tmp_path, get, sleep=lambda s: None)["es"] == "kept" and not calls
    all_slots.fetch("host/", ["es"], tmp_path, get, sleep=lambda s: None, refetch=True)
    assert calls and (tmp_path / "lang_es.json").read_text(encoding="utf-8") == '{"a": "new"}'


def test_the_table_says_when_each_text_was_fetched(tmp_path) -> None:
    (tmp_path / "slot_x").mkdir()
    for code in ("en", "es"):
        (tmp_path / "slot_x" / f"lang_{code}.json").write_text("{}", encoding="utf-8")
    [row] = all_slots.summary(tmp_path)
    assert len(row["fetched"]) == 10 and row["fetched"][4] == "-"
