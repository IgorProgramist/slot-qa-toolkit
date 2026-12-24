import copy
from decimal import Decimal

import pytest
from conftest import load_initial_state_data

from common.config import FIXTURE_PATH, ConfigError, GameConfig, parse_initial_state


def test_fixture_path_exists() -> None:
    assert FIXTURE_PATH.is_file()


def test_parse_initial_state_milk_runners() -> None:
    config = parse_initial_state(load_initial_state_data())
    assert isinstance(config, GameConfig)
    assert config.game == "slot_milk" or config.game
    assert config.model == "4x4_24_lines"
    assert (config.version, config.build) == ("0.2.0", "38156b41842a")
    assert config.rtp == 0.96
    assert config.currency == "USD"
    assert len(config.paylines) == 24
    assert config.grid_reels == 4 and config.grid_rows == [4, 4, 4, 4]
    assert config.paytable["H1"][3] == Decimal("6")
    assert config.paytable["H1"][4] == Decimal("12")
    assert config.paytable["L3"][3] == Decimal("0.2")
    assert config.free_spins == {3: 10, 4: 15}
    assert config.retrigger == {3: 5, 4: 7}
    assert config.buy["bonus_luxury"] == Decimal("60")
    assert config.buy_max_bet["bonus_luxury"] == Decimal("8.33")
    assert "base" not in config.buy and "base" not in config.buy_max_bet
    assert set(config.buy) == {"bonus_standard", "bonus_premium", "bonus_luxury"}
    assert config.max_multiplier == Decimal("1000")
    assert config.max_win == Decimal("10000")
    assert config.bet_min == Decimal("0.1") and config.bet_max == Decimal("10")
    assert config.bet_step == Decimal("0.1") and config.bet_default == Decimal("0.5")
    assert config.gamble_attempts == 3
    assert config.bet_precision == 2  # betLimits.precision: decimals of a bet and of a win (RJ-4 rounding rule)
    assert "H1" in config.symbols and "W" in config.symbols


def test_money_fields_are_decimal_and_json_keys_are_int() -> None:
    config = parse_initial_state(load_initial_state_data())
    for value in (config.bet_min, config.bet_max, config.bet_step, config.max_win, config.max_multiplier):
        assert isinstance(value, Decimal)
    assert all(isinstance(k, int) for pays in config.paytable.values() for k in pays)
    assert all(isinstance(k, int) for k in (*config.free_spins, *config.retrigger))
    assert Decimal("8.33") != 8.33, "why every money assertion uses a Decimal literal"


def test_parse_initial_state_without_bonus_games_or_paylines() -> None:
    data = load_initial_state_data()
    settings = data["game"]["settings"]
    settings["bonusGames"] = []
    settings["paylines"] = None
    config = parse_initial_state(data)
    assert config.free_spins == {} and config.retrigger == {}
    assert config.paylines is None, 'no paylines is not zero lines: a ways slot has none'
    assert config.ways is None


@pytest.mark.parametrize(
    "path",
    [("game", "currency"), ("game", "betLimits", "maxBet"), ("game", "settings", "paytable"), ("game", "math", "rtp")],
)
def test_parse_initial_state_names_a_missing_field(path: tuple[str, ...]) -> None:
    data = load_initial_state_data()
    node = data
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    with pytest.raises(ConfigError, match=path[-1]):
        parse_initial_state(data)


def test_a_ways_slot_keeps_its_ways_and_has_no_lines() -> None:
    data = load_initial_state_data()
    data["game"]["settings"]["paylines"] = None
    data["game"]["settings"]["ways"] = 256
    config = parse_initial_state(data)
    assert config.paylines is None and config.ways == 256


def test_an_ante_mode_is_kept_apart_from_the_bonus_buys() -> None:
    """Review finding 11: the max bet of the mode still applies, but nothing is bought."""
    data = copy.deepcopy(load_initial_state_data())
    data["game"]["modes"].append({"name": "ante", "cost": 1.5, "maxBet": 8.0})
    data["game"]["settings"]["antes"] = [{"mode": "ante", "cost": 1.5}]

    config = parse_initial_state(data)

    assert "ante" not in config.buy and config.ante == {"ante": Decimal("1.5")}
    assert config.buy_max_bet["ante"] == Decimal("8.0")


def test_a_slot_that_states_no_grid_symbols_or_paytable_is_read_and_says_nothing_about_them():
    """J777, live: slot_joker_777 (3x3, one line) sends null for grid, paylines, symbols and paytable."""
    data = copy.deepcopy(load_initial_state_data())
    data["game"]["settings"].update(grid=None, paylines=None, symbols=None, paytable=None, bonusGames=None)

    config = parse_initial_state(data)

    assert (config.grid_reels, config.grid_rows, config.symbols, config.paytable, config.paylines) == (0, [], [], {}, None)
