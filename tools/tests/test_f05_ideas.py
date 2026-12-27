"""The three ideas the author chose: Hold&Win coin recount (RJ-13), release gate card, map of shared builds."""

import pytest

from common.verdicts import Verdict
from round_checker.checker import check_round, coin_recount
from round_checker.tests.mutants import mutate_ack, real_round
from test_cases.gate import build_groups, render, verdict


def _state(total: float, paid: float) -> list[dict]:
    return [{"type": "prizeWinInfo", "totalWin": total, "wins": [{"prize": 0.5}, {"prize": 1.5}]},
            {"type": "holdWinEnd", "amount": paid, "totalWin": paid}]


@pytest.mark.parametrize(("paid", "verdict_"), [(2.0, Verdict.MATCH), (20.0, Verdict.MISMATCH)])
def test_the_round_pays_its_wins_and_the_hold_and_win_amount(paid, verdict_):
    spin, _, config, before = real_round()
    planted = mutate_ack(spin, lambda data: (data["round"].update(state=_state(2.0, 2.0)), data.update(win=paid)))

    assert {f.id: f.verdict for f in check_round(planted, None, config, before)}["RJ-13"] is verdict_


def test_coins_that_add_up_to_the_paid_amount_match():
    assert coin_recount(_state(2.0, 2.0)) == ("2.0", "2.0", Verdict.MATCH)


def test_a_paid_amount_above_the_coin_sum_is_a_mismatch():
    assert coin_recount(_state(2.0, 3.0))[2] is Verdict.MISMATCH


def test_a_round_without_listed_coins_is_not_judged():
    assert coin_recount([{"type": "holdWinEnd", "amount": 4.3}]) is None


def test_a_high_bug_blocks_and_an_unrun_case_leaves_the_gate_open():
    high = [{"id": "BUG-02", "severity": "High (виплата)", "slots": ["slot_a"]}]

    assert verdict("slot_a", high, ["pass"])[0] == "NO-GO"
    assert verdict("slot_b", high, ["pass", "not_run"])[0] == "НЕ ПОВНО"
    assert verdict("slot_b", high, ["pass", "fail"])[0] == "НЕ ПОВНО"
    assert verdict("slot_b", high, ["pass"])[0] == "GO"
    assert verdict("slot_b", high, [])[0] == "НЕ ПОВНО"


def test_slots_of_one_build_are_grouped_with_the_bugs_of_each():
    items = [{"slot": "slot_a", "title": "A", "build": "m 1 x"}, {"slot": "slot_b", "title": "B", "build": "m 1 x"},
             {"slot": "slot_c", "title": "C", "build": "m 1 y"}]
    bugs = [{"id": "BUG-03", "severity": "Low", "slots": ["slot_a"]}]

    assert build_groups(items, bugs) == [{"build": "m 1 x", "slots": ["A", "B"], "bugs": {"BUG-03": ["A"]}}]


def test_the_section_says_it_is_a_prototype_and_names_the_blocker():
    items = [{"slot": "slot_a", "title": "A", "build": "m 1 x", "cases": []}]
    html = render(items, [{"id": "BUG-02", "severity": "High", "slots": ["slot_a"]}])

    assert "Прототип" in html and "NO-GO" in html and "BUG-02" in html


def test_the_case_page_shows_the_gate_on_its_first_tab():
    from test_cases.page import render as case_page

    html = case_page([], bugs=[{"id": "BUG-02", "severity": "High", "slots": []}])

    assert "Прототип воріт релізу" in html.split('id="how">')[1].split("</section>")[0]


def test_a_blocker_of_every_slot_is_said_once_and_the_table_shows_the_rest():
    items = [{"slot": "slot_a", "title": "A", "build": "x", "cases": []}, {"slot": "slot_b", "title": "B", "build": "y", "cases": []}]
    bugs = [{"id": "BUG-07", "severity": "High", "slots": ["slot_a", "slot_b"]}, {"id": "BUG-02", "severity": "High", "slots": ["slot_b"]}]

    html = render(items, bugs)

    assert "BUG-07 блокує всі слоти" in html and html.count("NO-GO</b>") == 1
