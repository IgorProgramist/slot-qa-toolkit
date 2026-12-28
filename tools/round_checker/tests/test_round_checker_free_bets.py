"""The balance chain on real recordings made through the demo's Launch settings: free bets, and a restart in UAH."""

from pathlib import Path

from common.verdicts import Verdict
from run_slice import analyse

SAMPLES = Path(__file__).resolve().parents[3] / "tools/testdata/testing/real_samples"
FREE_BETS = SAMPLES / "frames_santas_free_bets_2026-12-27.jsonl"  # 5 free bets of 1 USD, Collect, one paid spin of 0.5
RESTART = SAMPLES / "frames_santas_uah_restart_2026-12-27.jsonl"  # opened in USD, restarted in UAH, two spins


def _wrong(path: Path) -> list[str]:
    return [f.id for f in analyse(path)[0] if f.verdict is Verdict.MISMATCH]


def _changed(tmp_path: Path, old: str, new: str) -> list[str]:
    text = FREE_BETS.read_text(encoding="utf-8")
    assert old in text
    (tmp_path / "frames.jsonl").write_text(text.replace(old, new, 1), encoding="utf-8")
    return _wrong(tmp_path / "frames.jsonl")


def test_free_bets_take_nothing_from_the_balance_and_pay_after_the_last_one() -> None:
    assert _wrong(FREE_BETS) == []


def test_a_restart_in_another_currency_starts_a_new_balance_chain() -> None:
    assert _wrong(RESTART) == []


def test_a_free_bet_win_that_is_not_added_to_the_free_total_is_named(tmp_path) -> None:
    assert "RJ-15 #3" in _changed(tmp_path, 'freeBetsBalance\\":5.2', 'freeBetsBalance\\":4.2')


def test_a_free_bet_counter_that_skips_is_named(tmp_path) -> None:
    assert "RJ-15 #1" in _changed(tmp_path, 'remainingBets\\":4', 'remainingBets\\":2')


def test_a_free_bet_without_its_counter_is_not_judged_as_wrong(tmp_path) -> None:
    assert _changed(tmp_path, '\\"remainingBets\\":0,', "") == []


def test_free_winnings_that_do_not_reach_the_balance_are_named(tmp_path) -> None:
    assert "RJ-5b #5" in _changed(tmp_path, 'balance\\":25006.7', 'balance\\":24999.5')
