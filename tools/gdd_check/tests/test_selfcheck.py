"""F07 T4: the config of a slot judged against itself. Each rule has a planted wrong value."""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gdd_check.selfcheck import findings, same_build  # noqa: E402

CLEAN = {"game": {
    "game": "slot_x", "currency": "USD", "gambleMaxAttempts": 3,
    "math": {"model": "3x3_3_lines", "build": "abc", "rtp": 0.96, "volatility": "medium"},
    "betLimits": {"precision": 2, "minBet": 0.1, "maxBet": 10.0, "step": 0.1, "maxWin": 10000.0,
                  "quickBets": [0.1, 0.5, 1.0, 10.0], "defaultBet": 0.5},
    "modes": [{"name": "base", "cost": 1.0, "maxBet": 10.0}, {"name": "buy_a", "cost": 20.0, "maxBet": 10.0},
              {"name": "buy_b", "cost": 40.0, "maxBet": 5.0}],
    "settings": {"maxMultiplier": 1000.0, "rtp": 0.96, "grid": {"reels": 3, "rows": [3, 3, 3]},
                 "paylines": [[0, 0, 0], [1, 1, 1]], "ante": None, "antes": [],
                 "bonusGames": [{"kind": "freeSpins", "buy": [{"mode": "buy_a"}, {"mode": "buy_b"}]}],
                 "symbols": [{"id": "A", "roles": []}, {"id": "W", "roles": ["wild"]}],
                 "paytable": {"A": {"2": 1.0, "3": 5.0}}},
}}


def codes(data: dict) -> list[str]:
    return [finding.code for finding in findings(data)]


def planted(*path, value) -> dict:
    data = copy.deepcopy(CLEAN)
    node = data["game"]
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return data


def test_a_config_that_agrees_with_itself_gives_nothing() -> None:
    assert codes(CLEAN) == []


@pytest.mark.parametrize("path, value, code", [
    (("betLimits", "defaultBet"), 0.3, "CFG-default-not-in-list"),
    (("betLimits", "quickBets"), [0.5, 1.0, 10.0], "CFG-min-not-in-list"),
    (("betLimits", "quickBets"), [0.1, 0.5, 1.0], "CFG-max-not-in-list"),
    (("betLimits", "quickBets"), [0.1, 1.0, 0.5, 10.0], "CFG-list-order"),
    (("betLimits", "quickBets"), [0.1, 0.5, 10.0, 20.0], "CFG-list-order"),
    (("betLimits", "maxWin"), 20000.0, "CFG-max-win"),
    (("modes", 2, "maxBet"), 4.95, "CFG-step"),
    (("modes", 2, "maxBet"), 3.0, "CFG-ceiling"),
    (("settings", "symbols"), [{"id": "A", "roles": []}, {"id": "Z", "roles": []}], "CFG-symbol-no-role"),
    (("settings", "paytable"), {"A": {"2": 5.0, "3": 1.0}}, "CFG-paytable-order"),
    (("settings", "paylines"), [[0, 0, 3]], "CFG-payline-outside"),
    (("settings", "paylines"), [[0, 0]], "CFG-payline-outside"),
    (("settings", "bonusGames"), [{"kind": "freeSpins", "buy": [{"mode": "buy_a"}]}], "CFG-mode-no-feature"),
    (("math", "volatility"), None, "CFG-missing"),
    (("math", "build"), None, "CFG-missing"),
])
def test_a_planted_wrong_value_is_named(path: tuple, value: object, code: str) -> None:
    assert code in codes(planted(*path, value=value))


def test_an_ante_mode_counts_as_having_a_feature() -> None:
    data = planted("modes", value=[*CLEAN["game"]["modes"], {"name": "ante", "cost": 1.5, "maxBet": 10.0}])
    data["game"]["settings"]["antes"] = [{"mode": "ante", "cost": 1.5}]

    assert codes(data) == []


def test_two_slots_of_one_build_and_currency_with_other_limits_are_named() -> None:
    other = planted("betLimits", "maxBet", value=30.0)

    found = same_build([("slot_x", CLEAN), ("slot_y", other)])

    assert [f.code for f in found] == ["CFG-same-build-differs"]
    assert "slot_y" in found[0].detail and "betLimits.maxBet" in found[0].detail


def test_two_equal_slots_of_one_build_give_nothing() -> None:
    assert same_build([("slot_x", CLEAN), ("slot_y", copy.deepcopy(CLEAN))]) == []
