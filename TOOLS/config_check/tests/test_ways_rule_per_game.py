"""Two ways slots, two wild rules: GLIFO multiplies each way, Joker 256 Ways the symbol's whole win."""

import dataclasses
from types import SimpleNamespace

from config_check.facts import check_observed_wins
from round_checker.tests.mutants import real_round

PAD = {"name": "P"}


def _cell(name, multiplier=0):
    return {"name": name, "wild": True, "multiplier": multiplier} if multiplier else {"name": name}


def _spin(win):
    board = [[PAD, _cell("L4"), PAD], [PAD, _cell("L4"), PAD], [PAD, _cell("L4"), PAD]]
    board[1] = [PAD, _cell("L4"), _cell("W", 5), PAD]
    board = [[PAD, _cell("L4"), _cell("Q"), PAD], [PAD, _cell("L4"), _cell("W", 5), PAD], [PAD, _cell("L4"), _cell("Q"), PAD]]
    state = [{"type": "reveal", "board": board}, {"type": "winInfo", "wins": [{"symbol": "L4", "kind": 3, "win": win}]}]
    return SimpleNamespace(ack=SimpleNamespace(seq=1, data=[{"data": {"bet": 1, "round": {"state": state}}}]))


def _verdict(title, win):
    _, _, config, _ = real_round()
    config = dataclasses.replace(config, game=title, grid_reels=3, grid_rows=[2, 2, 2], paylines=None, ways=8,
                                 paytable={"L4": {3: 1}})
    return check_observed_wins([_spin(win)], config)[0].verdict.value


def test_glifo_multiplies_only_the_way_through_the_wild() -> None:
    assert _verdict("GLIFO.EXE Ways", 6) == "match"  # 1 x1 + 1 x5


def test_joker_256_multiplies_the_whole_symbol_win() -> None:
    assert _verdict("Joker 256 Ways", 10) == "match"  # 2 ways x 5
    assert _verdict("Joker 256 Ways", 6) == "mismatch"
