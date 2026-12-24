"""T9: rules facts against config facts, second sources inside the game's own data, and what was never played."""

import copy
import json

from common.config import FIXTURE_PATH, parse_initial_state
from common.frames import read_frames
from common.verdicts import Verdict
from config_check.facts import build_fact_table, check_second_sources, config_facts
from config_check.texts import render, rules_text
from conftest import load_initial_state_data
from frame_decoder.decoder import decode_all, pair_acks


def _config():
    return parse_initial_state(load_initial_state_data())


def _spins():
    return [e for e in pair_acks(decode_all(read_frames(FIXTURE_PATH))) if e.request.event == "spin"]


def _by_id(findings):
    return {f.id: f for f in findings}


def test_table_has_a_verdict_for_every_config_fact():
    table = _by_id(build_fact_table(_config(), {}, _spins()))

    assert set(config_facts(_config())) <= set(table)
    assert table["rtp"].verdict is Verdict.NOT_STATED


def test_seeded_text_4_of_a_kind_10_vs_config_12_is_mismatch():
    table = _by_id(build_fact_table(_config(), {"paytable.H1.4": 10}, _spins()))

    assert (table["paytable.H1.4"].verdict, table["paytable.H1.4"].actual) == (Verdict.MISMATCH, "12")


def test_seeded_L3_text_0_3_vs_config_0_2_is_mismatch():
    table = _by_id(build_fact_table(_config(), {"paytable.L3.3": 0.3}, _spins()))

    assert table["paytable.L3.3"].verdict is Verdict.MISMATCH


def test_free_spins_and_buy_modes_never_played_are_not_observed():
    table = _by_id(build_fact_table(_config(), {}, _spins()))

    assert table["played free_spins"].verdict is Verdict.NOT_OBSERVED
    assert table["played buy.bonus_luxury"].verdict is Verdict.NOT_OBSERVED


def test_a_buy_mode_that_was_spun_is_marked_as_played():
    spins = _spins()
    spins[0].ack.data[0]["data"]["mode"] = "bonus_luxury"

    table = _by_id(build_fact_table(_config(), {}, spins))

    assert (table["played buy.bonus_luxury"].verdict, table["played buy.bonus_luxury"].actual) == (Verdict.MATCH, "1")


def test_second_sources_agree_on_the_real_capture():
    findings = check_second_sources(load_initial_state_data(), _spins())

    assert {f.id for f in findings} >= {"SRC build", "SRC rtp", "SRC max_win", "SRC buy.bonus_standard"}
    assert [f for f in findings if f.verdict is not Verdict.MATCH] == []


def test_a_second_source_that_disagrees_is_a_mismatch_with_both_values():
    data = copy.deepcopy(load_initial_state_data())
    data["game"]["settings"]["maxWin"] = 10400
    data["game"]["settings"]["bonusGames"][0]["buy"][0]["cost"] = 25.0

    findings = _by_id(check_second_sources(data, _spins()))

    assert findings["SRC max_win"].verdict is Verdict.MISMATCH
    assert (findings["SRC buy.bonus_standard"].expected, findings["SRC buy.bonus_standard"].actual) == ("20.0", "25.0")


def test_without_a_spin_the_build_has_no_second_source():
    findings = _by_id(check_second_sources(load_initial_state_data(), []))

    assert findings["SRC build"].verdict is Verdict.NOT_OBSERVED


def test_base_mode_is_not_a_buy_mode():
    assert "buy.base" not in config_facts(_config())


def test_rules_text_keeps_only_the_rule_keys():
    lang = {"PT_INTRO": "a", "rules.cap.text": "b", "pt.intro": "c", "GAMBLE_WON": "d", "intro.start": "e"}

    assert rules_text(lang) == "PT_INTRO: a\nrules.cap.text: b\npt.intro: c\nintro.start: e"


def test_render_fills_the_placeholders_the_config_answers_and_leaves_the_rest():
    text = "{fs3}/{fs4} spins, +{r4}, cap {cap}× of {cols}x{rows}, {lines} lines, {mini}"

    assert render(text, _config()) == "10/15 spins, +7, cap 1000× of 4x4, 24 lines, {mini}"


def test_the_saved_language_files_hold_rule_texts():
    for name in ("milk", "santas", "glifo_lighthouse"):
        path = FIXTURE_PATH.parent / f"lang_en_{name}.json"

        assert len(rules_text(json.loads(path.read_text(encoding="utf-8"))).splitlines()) > 30, name
