"""Test cases generated from a slot's own config: every number in them has a named source, nothing is invented."""

import copy
import csv
import json
from pathlib import Path

import pytest
from conftest import load_initial_state_data
from slot_inventory.inventory import read_initial_data
from testcase_gen.generate import COLUMNS, generate_cases, main, write_cases

TEMPLATE = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "test_cases_template.csv"


def _cases(data=None):
    return generate_cases("slot_milk", data or load_initial_state_data())


def _with(feature: str, data=None) -> list[dict]:
    return [c for c in _cases(data) if c["feature"] == feature]


def test_columns_are_the_project_template():
    assert ",".join(COLUMNS) == TEMPLATE.read_text(encoding="utf-8").splitlines()[0]


def test_every_case_has_a_unique_id_a_source_steps_and_an_expected_result():
    cases = _cases()

    assert len({c["id"] for c in cases}) == len(cases)
    for case in cases:
        assert case["requirement_source"] and case["steps"] and case["expected_exact"], case["id"]
        assert set(case) == set(COLUMNS)
        assert (case["status"], case["human_verified"]) == ("not_run", "no")


def test_one_paytable_case_per_symbol_and_count_with_the_exact_win_at_the_default_bet():
    paytable = load_initial_state_data()["game"]["settings"]["paytable"]
    cases = _with("paytable")

    assert len(cases) == sum(len(pays) for pays in paytable.values())
    h1x4 = next(c for c in cases if "H1" in c["steps"] and "4" in c["expected_exact"] and "12" in c["expected_exact"])
    assert "6 USD" in h1x4["expected_exact"]  # pay 12 x default bet 0.5
    assert h1x4["requirement_source"] == "initial_state settings.paytable.H1.4; REL-1.1"


def test_the_reconnect_case_cuts_in_a_way_that_really_closes_the_socket():
    """The DevTools Offline switch leaves an open WebSocket alive, so a tester who follows it tests nothing."""
    steps = [c["steps"] for c in _with("reconnect")]

    assert not any("Offline" in s for s in steps)
    assert any("перезавантажити сторінку" in s for s in steps)


def test_the_santas_cases_call_the_stocking_what_the_game_calls_it():
    cases = _slot_cases("slot_santas_jugs")
    text = " ".join(f"{c['steps']} {c['expected_exact']}" for c in cases).lower()

    assert "шкарпет" in text and "панч" not in text


def test_buy_prices_are_cost_times_the_default_bet():
    cases = _with("buy_bonus")

    assert any("bonus_luxury" in c["steps"] and "30 USD" in c["expected_exact"] for c in cases)


def test_free_spin_cases_follow_the_config():
    text = " ".join(c["expected_exact"] for c in _with("free_spins"))

    assert "10" in text and "15" in text


def test_hold_and_win_cases_only_for_a_slot_that_has_it():
    data = copy.deepcopy(load_initial_state_data())
    assert _with("hold_and_win") == []
    data["game"]["settings"]["bonusGames"].append({"kind": "holdWin", "buy": []})

    assert len(_with("hold_and_win", data)) >= 3


def test_gamble_cases_only_when_gamble_is_on():
    data = copy.deepcopy(load_initial_state_data())
    assert _with("gamble")
    data["game"]["gambleEnabled"] = False

    assert _with("gamble", data) == []


def test_the_vacancy_areas_are_covered():
    features = {c["feature"] for c in _cases()}

    assert {"bet_limits", "win_cap", "autoplay", "turbo", "history", "reconnect", "layout", "localisation", "fairness"} <= features


def test_the_csv_round_trips(tmp_path):
    path = write_cases(_cases(), tmp_path / "cases.csv")

    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == _cases()


def test_cli_writes_the_cases_of_a_captured_slot(tmp_path, capsys):
    from common.config import FIXTURE_PATH

    assert main([str(FIXTURE_PATH), "slot_milk", str(tmp_path / "o.csv")]) == 0
    assert main([str(tmp_path / "ghost.jsonl"), "slot_milk", str(tmp_path / "p.csv")]) == 2


WORKLOG = Path(__file__).resolve().parents[3]
LANG = ("slot_milk", "slot_santas_jugs", "slot_glifo_lighthouse")


def _slot_cases(slot: str) -> list[dict]:
    frames = WORKLOG / "tools/testdata/deployment" / "report" / "evidence" / slot / "2026-12-22_inventory" / "frames.jsonl"
    lang = json.loads((WORKLOG / "tools/testdata/testing" / "real_samples" / "lang" / slot / "lang_en.json").read_text(encoding="utf-8-sig"))
    return generate_cases(slot, read_initial_data(frames), lang)


def _sources(cases: list[dict]) -> str:
    return " ".join(c["requirement_source"] for c in cases)


@pytest.mark.parametrize(
    "slot, keys",
    [
        ("slot_milk", ["PT_FS_2", "PT_FS_3", "PT_FS_4", "PT_FS_5", "HTP_F4_BODY", "HTP_Y2_LUX"]),
        ("slot_santas_jugs", ["PT_JUG_SYMBOLS_2", "PT_JUGS_3", "PT_JUGS_5", "PT_JUGS_6", "PT_HW_TRIGGER_2", "PT_HW_TRIGGER_3",
                              "PT_HW_TRIGGER_4", "HTP_BB_S3_EX", "PT_WILD_4", "PT_HW_RESPINS_4", "PT_HW_RESPINS_6", "PT_HW_END_2"]),
        ("slot_glifo_lighthouse", ["rules.fs.sum", "rules.fs.wilds", "rules.ways.symbol", "rules.hw.add", "rules.hw.mv",
                                   "rules.hw.cp", "rules.hw.mul", "rules.hw.order", "rules.hw.respins", "rules.dc.text"]),
    ],
)
def test_every_slot_mechanic_of_the_rules_has_a_case_that_names_its_source(slot, keys):
    """Review findings 13, 14, 17."""
    sources = _sources(_slot_cases(slot))

    assert [key for key in keys if key not in sources] == []


def test_hold_and_win_expectations_are_exact():
    """Review finding 15."""
    santas = [c for c in _slot_cases("slot_santas_jugs") if c["feature"] == "hold_and_win"]
    text = " ".join(c["expected_exact"] for c in santas)

    assert "3 респіни" in text and "множник клітинки" in text and "GRAND" in text
    assert "названа в правилах" not in text and "сумі монет" not in text


def test_double_chance_is_a_dearer_spin_and_never_a_buy():
    """Review finding 11."""
    cases = _slot_cases("slot_glifo_lighthouse")
    buys = " ".join(c["steps"] for c in cases if c["feature"] == "buy_bonus")
    dc = [c for c in cases if c["feature"] == "double_chance"]

    assert "ante" not in buys and any("0.75 USD" in c["expected_exact"] for c in dc)


def test_the_paytable_cases_say_they_assume_no_multiplier():
    """Review finding 10."""
    assert all("без множників" in c["expected_exact"] for c in _slot_cases("slot_glifo_lighthouse") if c["feature"] == "paytable")


def test_ukrainian_agreement():
    """Review findings 16, 21."""
    for slot in LANG:
        text = " ".join(c["steps"] + " " + c["expected_exact"] for c in _slot_cases(slot))
        assert "одній шляху" not in text and "24 ліній" not in text and "4 барабанів" not in text.replace("з 4 барабанів", "")
    assert "24 лінії" in " ".join(c["expected_exact"] for c in _slot_cases("slot_milk"))
    assert "20 ліній" in " ".join(c["expected_exact"] for c in _slot_cases("slot_santas_jugs"))
    assert "256 шляхів" in " ".join(c["expected_exact"] for c in _slot_cases("slot_glifo_lighthouse"))


def test_autoplay_stops_only_for_what_the_rules_say():
    """Review finding 22."""
    stops = {slot: " ".join(c["steps"] for c in _slot_cases(slot) if c["feature"] == "autoplay") for slot in LANG}

    assert "зміни ставки" not in stops["slot_milk"] and "зміни ставки" not in stops["slot_glifo_lighthouse"]
    assert "зміни ставки" in stops["slot_santas_jugs"]
    assert "Gamble" in stops["slot_milk"] and "Buy bonus" in stops["slot_milk"]


def test_a_mode_with_a_lower_max_bet_has_its_own_case():
    """Review finding 22."""
    milk = " ".join(c["steps"] + c["expected_exact"] for c in _slot_cases("slot_milk") if c["feature"] == "bet_limits")
    santas = " ".join(c["expected_exact"] for c in _slot_cases("slot_santas_jugs") if c["feature"] == "bet_limits")

    assert "Luxury" in milk and "8.33" in milk
    assert "7.14" in santas and "4 USD" in santas


def test_expected_results_are_single_statements_not_questions():
    """Verification review C0, C5, C7: no team question, no either-or, no reference to a config a tester cannot see."""
    for slot in LANG:
        expected = " ".join(c["expected_exact"] for c in _slot_cases(slot))
        assert "питання" not in expected and " або ставка " not in expected and "у конфігу" not in expected, slot


@pytest.mark.parametrize(
    "slot, names",
    [
        ("slot_glifo_lighthouse", ["STORM SPINS", "HOLD THE LIGHT"]),
        ("slot_milk", ["Standard", "Premium", "Luxury"]),
        ("slot_santas_jugs", ["Multi Gift", "Expand Gift", "Boost Gift", "Santa's Sack"]),
    ],
)
def test_bonus_buys_are_named_as_on_the_screen(slot, names):
    """Verification review C2: the tester sees tile names, not config keys."""
    steps = " ".join(c["steps"] for c in _slot_cases(slot) if c["feature"] == "buy_bonus")

    assert [name for name in names if name not in steps] == []


def test_a_wild_only_line_needs_a_fourth_symbol_that_is_not_a_line_symbol():
    """Verification review C6: in Milk a line is read by the first game symbol."""
    wild = [c for c in _slot_cases("slot_milk") if c["feature"] == "paytable" and " × W" in c["expected_exact"]]

    assert wild and all("Scatter" in c["steps"] for c in wild if c["expected_exact"].startswith("3 ×"))


def test_a_clear_rule_carries_no_two_readings_tag():
    """rules.fs.sum says it plainly (each way pays x the sum of its wilds): the tag of reviewer E9 is gone (F02)."""
    cases = [c for c in _slot_cases("slot_glifo_lighthouse") if "rules.fs.sum" in c["requirement_source"]]

    assert cases and not any("два прочитання" in c["requirement_source"] for c in cases)


def test_case_sources_use_the_checklist_ids():
    """Verification review C9, C11."""
    cases = _slot_cases("slot_milk")

    assert not [c for c in cases if "PT_INFO;" in c["requirement_source"] or c["requirement_source"].endswith("rules PT_INFO")]
    assert any("CS-2" in c["requirement_source"] for c in cases)
    assert all("REL-1.3" in c["requirement_source"] for c in cases if "maxBet" in c["requirement_source"])
