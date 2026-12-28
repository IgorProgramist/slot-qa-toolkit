"""A win the server forgot to declare is invisible to a check that starts from the declared wins."""

import dataclasses
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from config_check.missed import checked_boards, compare_wins, main, unknown_wins
from round_checker.tests.mutants import real_round


def _config(**changes):
    _, _, config, _ = real_round()
    base = {"grid_reels": 3, "grid_rows": [3, 3, 3], "paylines": [[0, 0, 0], [1, 1, 1]], "ways": None,
            "paytable": {"A": {3: Decimal(5)}, "K": {3: Decimal(2)}}}
    return dataclasses.replace(config, **{**base, **changes})


def _cell(name, **flags):
    return {"name": name, **flags}


def _board(*reels):
    """Reels top to bottom, wrapped in one padding cell above and below, as the game sends them."""
    return [[_cell("P"), *[c if isinstance(c, dict) else _cell(c) for c in reel], _cell("P")] for reel in reels]


def _spin(board, wins):
    state = [{"type": "reveal", "board": board}, {"type": "winInfo", "wins": wins}]
    ack = SimpleNamespace(seq=7, data=[{"data": {"bet": 1, "round": {"state": state}}}])
    return SimpleNamespace(ack=ack)


def _line_win(symbol, *rows):
    return {"symbol": symbol, "kind": len(rows), "positions": [{"reel": r, "row": row + 1} for r, row in enumerate(rows)]}


W = _cell("W", wild=True, multiplier=1)


def test_a_line_the_server_did_not_declare_is_reported() -> None:
    board = _board(["A", "K", "Q"], [W, "K", "J"], ["A", "K", "T"])
    found = compare_wins([_spin(board, [_line_win("A", 0, 0, 0)])], _config())
    assert [(f.kind, f.symbol, f.length) for f in found] == [("missed", "K", 3)]


def test_all_lines_declared_is_clean() -> None:
    board = _board(["A", "K", "Q"], [W, "K", "J"], ["A", "K", "T"])
    spin = _spin(board, [_line_win("A", 0, 0, 0), _line_win("K", 1, 1, 1)])
    assert compare_wins([spin], _config()) == []


def test_a_declared_line_that_is_not_on_the_board_is_reported() -> None:
    board = _board(["Q", "J", "T"], ["J", "T", "Q"], ["T", "Q", "J"])
    found = compare_wins([_spin(board, [_line_win("A", 0, 0, 0)])], _config())
    assert [(f.kind, f.symbol) for f in found] == [("unexpected", "A")]


def test_wild_first_counts_and_a_gap_stops_the_run() -> None:
    board = _board([W, "A", "Q"], ["A", "Q", "J"], ["A", "A", "T"])
    found = compare_wins([_spin(board, [])], _config())
    assert [(f.kind, f.symbol, f.length) for f in found] == [("missed", "A", 3)], "line 2 is A Q A: a gap"


def test_ways_need_the_symbol_on_reel_one_and_a_wild_continues_it() -> None:
    board = _board(["A", "Q", "J"], ["T", W, "Q"], ["J", "T", "A"])
    config = _config(paylines=None, ways=27)
    assert [(f.kind, f.symbol) for f in compare_wins([_spin(board, [])], config)] == [("missed", "A")]
    declared = {"symbol": "A", "kind": 3, "positions": []}
    assert compare_wins([_spin(board, [declared])], config) == []
    k_only_as_wild = _board(["Q", W, "J"], [W, "J", "T"], ["K", "Q", "T"])
    assert compare_wins([_spin(k_only_as_wild, [])], config) == [], "K is not on reel 1: a question, not a miss"


def test_a_later_step_with_a_board_replaces_the_revealed_one() -> None:
    revealed = _board(["A", "K", "Q"], ["J", "T", "J"], ["A", "T", "T"])
    expanded = _board(["A", "K", "Q"], [W, W, W], ["A", "T", "T"])
    state = [{"type": "reveal", "board": revealed}, {"type": "expandReels", "board": expanded},
             {"type": "winInfo", "wins": [_line_win("A", 0, 0, 0)]}]
    spin = SimpleNamespace(ack=SimpleNamespace(seq=7, data=[{"data": {"round": {"state": state}}}]))
    assert compare_wins([spin], _config()) == []


def test_a_wild_named_w_without_the_flag_still_substitutes() -> None:
    board = _board(["A", "K", "Q"], ["W", "J", "T"], ["A", "T", "T"])
    assert compare_wins([_spin(board, [_line_win("A", 0, 0, 0)])], _config()) == []


def test_a_pay_without_a_line_index_is_not_a_line_win() -> None:
    board = _board(["A", "Q", "Q"], ["J", "J", "A"], ["A", "T", "T"])
    anywhere = {"symbol": "A", "kind": 3, "positions": [], "meta": {"multiplier": 1}}
    assert compare_wins([_spin(board, [anywhere])], _config()) == []


def test_a_board_that_cannot_be_judged_is_not_counted_as_checked() -> None:
    spins = [_spin(_board(["A"], ["A"], ["A"]), [])]
    assert checked_boards(spins, _config()) == 1
    assert checked_boards(spins, _config(paylines=None, ways=None)) == 0, "no lines and no ways: nothing was compared"
    assert checked_boards(spins, _config(paytable={})) == 0, "no paytable: nothing can be expected"


def test_a_folder_that_was_not_checked_keeps_the_run_from_being_clean(tmp_path) -> None:
    sample = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples" / "frames_milk_runners_2026-12-21.jsonl"
    for name, text in (("good", sample.read_text(encoding="utf-8")), ("empty", "")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "frames.jsonl").write_text(text, encoding="utf-8")

    assert main([str(tmp_path / "good")]) == 0
    assert main([str(tmp_path / "good"), str(tmp_path / "empty")]) == 2


def test_a_win_of_a_symbol_the_paytable_does_not_have_is_named_not_dropped() -> None:
    spins = [_spin(_board(["A"], ["A"], ["A"]), [{"symbol": "ZZ", "kind": 3, "positions": []}])]

    assert unknown_wins(spins, _config()) == [(7, 0, "ZZ")]
    assert unknown_wins([_spin(_board(["A"], ["A"], ["A"]), [_line_win("A", 0, 0, 0)])], _config()) == []


def test_a_board_without_geometry_is_skipped() -> None:
    config = _config(paylines=None, ways=None)
    assert compare_wins([_spin(_board(["A"], ["A"], ["A"]), [])], config) == []


def test_a_folder_without_a_recording_is_not_checked_rather_than_a_difference(tmp_path, capsys) -> None:
    assert main([str(tmp_path / "no_such_run")]) == 2
    assert "not checked" in capsys.readouterr().out

