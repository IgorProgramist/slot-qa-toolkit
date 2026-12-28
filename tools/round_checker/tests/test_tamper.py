"""Does the checker notice an error that was planted on purpose? Copies of real recordings, one number changed."""
from pathlib import Path

from common.config import FIXTURE_PATH
from round_checker.tamper import tamper


def _by_label(rows):
    return {row["what"]: row for row in rows}


def test_a_changed_payout_a_changed_stake_and_a_changed_balance_are_all_caught():
    rows = _by_label(tamper([FIXTURE_PATH]))

    for what in ("win in the answer +0.10", "stake twice as large", "balance 0.50 lower"):
        assert rows[what]["tried"] >= 1 and rows[what]["caught"] == rows[what]["tried"], what


def test_a_win_removed_everywhere_at_once_is_caught_by_the_board_check():
    """The round checks cannot see it; the wins read from the board can."""
    row = _by_label(tamper([FIXTURE_PATH]))["a win missing from the steps and from the payout"]

    assert row["tried"] >= 1 and row["caught"] == row["tried"]


def test_the_board_catches_it_without_the_balance_of_a_later_spin():
    """A server that forgot a win would show the lower balance later too: the copy ends before the next spin."""
    worklog = Path(__file__).resolve().parents[3]
    recording = worklog / "tools/testdata/deployment" / "report" / "evidence" / "slot_milk" / "2026-12-22_live" / "frames.jsonl"
    row = _by_label(tamper([recording]))["a win missing from the steps and from the payout"]

    assert row["tried"] >= 1 and row["caught"] == row["tried"]


def test_a_change_that_does_not_fit_a_round_is_not_counted():
    row = _by_label(tamper([FIXTURE_PATH]))["free spin total +1"]

    assert row["tried"] == 0 and row["caught"] == 0


def test_every_mutation_is_really_planted_and_caught_where_it_fits():
    """A mutation that silently stops applying would just vanish from the report table."""
    rows = _by_label(tamper([FIXTURE_PATH]))
    glifo = _by_label(tamper([Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples" / "frames_glifo_freespins_2026-12-22.jsonl"]))

    for what in ("one win of a step +0.10, with its total", "a win step missing"):
        assert rows[what]["tried"] >= 1 and rows[what]["caught"] == rows[what]["tried"], what
    assert glifo["free spin total +1"]["tried"] >= 1 and glifo["free spin total +1"]["caught"] == glifo["free spin total +1"]["tried"]


def test_the_recordings_themselves_are_not_touched():
    before = FIXTURE_PATH.read_bytes()
    tamper([FIXTURE_PATH])

    assert FIXTURE_PATH.read_bytes() == before


def test_a_bigger_bet_and_a_bigger_step_total_are_planted_and_caught():
    rows = _by_label(tamper([FIXTURE_PATH]))
    for what in ("bet, stake and win ten times larger than asked", "a step total +5.00, its own wins unchanged"):
        assert rows[what]["tried"] >= 1 and rows[what]["caught"] == rows[what]["tried"], what


def test_a_bonus_that_never_starts_is_caught_by_the_scatter_count():
    recording = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples" / "frames_glifo_freespins_2026-12-22.jsonl"
    row = _by_label(tamper([recording]))["a triggered bonus that never starts"]
    assert row["tried"] >= 1 and row["caught"] == row["tried"]
