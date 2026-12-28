"""Joker 777 sends no lines and no paytable: they are taken from the screen and the rules."""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from config_check.missed import checked_boards, compare_wins, load, public_rules

RECORDING = (Path(__file__).resolve().parents[3] / "tools/testdata/deployment" / "report" / "evidence" /
             "slot_joker_777" / "2026-12-22_spins30" / "frames.jsonl")


def _spin(line: str, *wins: tuple[str, int, float], bet: float = 0.5):
    """A reveal whose middle row is `line`; filler above and below, one padding cell at each end."""
    board = [[{"name": n} for n in ("P", "BELL", name, "SEVEN", "P")] for name in line.split()]
    declared = [{"symbol": symbol, "kind": kind, "win": mult * bet} for symbol, kind, mult in wins]
    state = [{"type": "reveal", "board": board}, {"type": "winInfo", "wins": declared}]
    return SimpleNamespace(ack=SimpleNamespace(seq=7, data=[{"data": {"bet": bet, "round": {"state": state}}}]))


@pytest.mark.parametrize("line, win", [
    ("SEVEN SEVEN SEVEN", ("SEVEN", 3, 25)),
    ("SEVEN W SEVEN", ("SEVEN", 3, 25)),
    ("W W W", ("W", 3, 100)),
    ("MELON MELON MELON", ("MELON", 3, 8)),
    ("GRAPES GRAPES BAR", ("GRAPES", 3, 7)),
    ("W LEMON BAR", ("LEMON", 3, 4)),
    ("BAR BAR BAR", ("BAR", 3, 10)),
    ("W W BAR", ("BAR", 3, 10)),
    ("CHERRY CHERRY BAR", ("CHERRY", 3, 3)),
    ("CHERRY CHERRY LEMON", ("CHERRY", 2, 2)),
    ("W CHERRY LEMON", ("CHERRY", 2, 2)),
    ("CHERRY BELL MELON", ("CHERRY", 1, 1)),
    ("W BELL MELON", ("W", 1, 1)),
])
def test_a_winning_line_is_expected_and_reported_when_not_declared(line, win) -> None:
    rules = public_rules("slot_joker_777")

    assert compare_wins([_spin(line, win)], rules) == []
    missing = compare_wins([_spin(line)], rules)
    assert [(d.kind, d.symbol, d.length) for d in missing] == [("missed", win[0], win[1])]


@pytest.mark.parametrize("line", [
    "BELL BELL BAR",      # a bell is not a fruit
    "SEVEN SEVEN BAR",    # neither is a seven
    "MELON BAR MELON",    # BAR completes a pair only on reel 3
    "LEMON CHERRY CHERRY",  # cherries count from reel 1
    "LEMON W MELON",      # a lone joker pays only on reel 1
    "SEVEN SEVEN BELL",
])
def test_a_line_without_a_win_stays_clean(line) -> None:
    assert compare_wins([_spin(line)], public_rules("slot_joker_777")) == []


def test_a_win_of_another_size_is_reported_both_ways() -> None:
    rules = public_rules("slot_joker_777")

    less = compare_wins([_spin("MELON MELON BAR", ("MELON", 3, 5))], rules)
    extra = compare_wins([_spin("SEVEN SEVEN BELL", ("SEVEN", 3, 25))], rules)

    assert [d.kind for d in less] == ["missed"] and [(d.kind, d.symbol) for d in extra] == [("unexpected", "SEVEN")]


def _copied(tmp_path: Path, slot: str) -> Path:
    folder = tmp_path / slot / "run"
    folder.mkdir(parents=True)
    shutil.copy(RECORDING, folder / "frames.jsonl")
    return folder / "frames.jsonl"


def test_the_slot_folder_brings_the_public_rules_and_the_boards_are_judged(tmp_path) -> None:
    spins, config = load(_copied(tmp_path, "slot_joker_777"))

    assert checked_boards(spins, config) >= 30 and compare_wins(spins, config) == []


def test_a_slot_without_lines_and_without_a_table_is_still_skipped(tmp_path) -> None:
    spins, config = load(_copied(tmp_path, "slot_other"))

    assert checked_boards(spins, config) == 0 and compare_wins(spins, config) == []
