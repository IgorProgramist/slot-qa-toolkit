"""RJ-14: the money of a jugs Hold and Win is the line wins plus every coin, times the multiplier of its cell."""

import copy
from decimal import Decimal
from types import SimpleNamespace

import pytest

from common.verdicts import Verdict
from round_checker import checker
from round_checker.checker import holdwin_money


def _coin(reel, row, prize, **more):
    return {"reel": reel, "row": row, "prize": prize, **more}


def _cells(*places):
    return [{"reel": reel, "row": row} for reel, row in places]


# Built like the recorded rounds: a line win of 0.4, a x2 cell under one carried coin, a boost, then a purple symbol
# that puts x3 on an empty cell and a coin that lands on it later.
STATE = [
    {"type": "winInfo", "totalWin": 0.4, "wins": []},
    {"type": "holdWinStart", "carried": [_coin(0, 0, 1.0), _coin(1, 0, 3.0)], "spawned": [],
     "multipliers": [{"reel": 1, "row": 0, "multiplier": 2}],
     "boost": _coin(2, 0, 1.0, boosted=_cells((0, 0), (1, 0))), "accumulated": 11.4},
    {"type": "respin", "landed": [{"reel": 3, "row": 0, "kind": "S1", "added": 3, "multiplier": 3}], "accumulated": 11.4},
    {"type": "respin", "landed": [{"reel": 3, "row": 1, "kind": "S2", "rowAdded": True}], "accumulated": 11.4},
    {"type": "respin", "landed": [_coin(3, 0, 1.0, kind="coin")], "accumulated": 14.4},
    {"type": "finalWin", "amount": 14.4},
]
BET = Decimal("0.5")


def _changed(change):
    state = copy.deepcopy(STATE)
    change(state)
    return holdwin_money(state, cap=Decimal(5000) * BET)


def test_a_round_that_adds_up_is_clean() -> None:
    assert holdwin_money(STATE, cap=Decimal(5000) * BET) is None


def test_a_stated_total_that_is_not_the_sum_of_the_coins_is_named() -> None:
    expected, actual, note = _changed(lambda state: state[4].update(accumulated=13.4))

    assert (expected, actual) == ("14.4", "13.4") and "respin 3" in note


def test_a_payout_that_differs_from_the_collected_money_is_named() -> None:
    expected, actual, note = _changed(lambda state: state[5].update(amount=20))

    assert (expected, actual) == ("14.4", "20") and "paid" in note


def test_a_boost_that_skips_a_coin_is_named() -> None:
    expected, actual, note = _changed(lambda state: state[1]["boost"].update(boosted=_cells((0, 0))))

    assert (expected, actual) == ("2 coins boosted", "1") and "boost" in note


def test_the_win_cap_stops_the_total() -> None:
    def cap(state):
        state[4]["accumulated"] = state[5]["amount"] = 12

    assert holdwin_money(_capped(cap), cap=Decimal(12)) is None


def _capped(change):
    state = copy.deepcopy(STATE)
    change(state)
    return state


def _judged(state, win="14.4"):
    fields = {name: None for name in ("finished_ulid", "before", "after")}
    context = checker._Round(request={}, ack={"bet": 0.5, "win": win, "round": {"state": state}},
                             finished_has_ack_data=False, finished_seen=False,
                             config=SimpleNamespace(max_win=Decimal(10000), max_multiplier=Decimal(5000)),
                             source="t", **fields)
    return checker._rj14(context)[0]


def test_a_round_that_adds_up_and_is_credited_matches() -> None:
    assert _judged(STATE).verdict is Verdict.MATCH


def test_money_credited_that_is_not_the_payout_is_named() -> None:
    found = _judged(STATE, win="15.4")

    assert found.verdict is Verdict.MISMATCH and "credited" in found.note


def test_a_bonus_without_a_payout_step_is_not_called_clean() -> None:
    assert _judged(STATE[:-1]).verdict is Verdict.NOT_OBSERVED


def test_a_full_grid_pays_the_grand_which_is_not_judged() -> None:
    def full(state):
        state[1]["rows"] = 1  # five reels, one row: five coins fill it
        state[4]["landed"].append(_coin(4, 0, 0, kind="coin"))

    state = _capped(full)

    assert _judged(state).verdict is Verdict.NOT_OBSERVED


@pytest.mark.parametrize("purple", [{"added": 3, "multiplier": 5}, {"added": 9, "multiplier": 9}])
def test_a_multiplier_that_does_not_add_up_or_passes_seven_is_named(purple) -> None:
    expected, actual, note = _changed(lambda state: state[2]["landed"][0].update(purple))

    assert "multiplier" in note


def test_a_round_without_this_step_format_is_not_judged() -> None:
    assert holdwin_money([{"type": "reveal"}, {"type": "finalWin", "amount": 1}], cap=Decimal(100)) is None
