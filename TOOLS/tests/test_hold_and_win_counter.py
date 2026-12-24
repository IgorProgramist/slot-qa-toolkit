"""Hold and Win: a new coin resets the respin counter, an empty respin takes one, the bonus ends when none are left."""

from pathlib import Path

import pytest

from common.verdicts import Verdict
from round_checker.checker import check_round
from round_checker.tests.mutants import mutate_ack, real_round
from run_slice import analyse

BASE = Path(__file__).resolve().parents[2]


def _rows(steps: list[dict]) -> dict:
    spin, _, config, before = real_round()
    planted = mutate_ack(spin, lambda data: data["round"]["state"].extend(steps))
    return {f.id: f for f in check_round(planted, None, config, before)}


def _respins(*pairs):
    return [{"type": "holdWinStart", "respins": 3}] + [{"type": "respin", "respins": left, "landed": [{}] * landed, "accumulated": 1.0} for left, landed in pairs]


def _counts(*amounts):
    return [{"type": "updateHoldWinSpins", "amount": amount, "total": 3} for amount in amounts]


@pytest.mark.parametrize("steps", [_respins((2, 0), (3, 1), (2, 0), (1, 0), (0, 0)), _counts(1, 2, 0, 1, 2, 3)])
def test_a_counter_that_behaves_gives_no_row(steps) -> None:
    assert "RJ-12" not in _rows(steps)


@pytest.mark.parametrize("steps", [
    _respins((2, 0), (2, 1), (1, 0), (0, 0)),  # a coin landed and the counter was not reset
    _respins((2, 0), (2, 0), (0, 0)),  # an empty respin took nothing
    _respins((2, 0), (1, 0)),  # ended with respins left
    _counts(1, 3),  # two respins counted at once
    _counts(1, 2),  # ended before the counter was used up
    _respins((2, 0), (1, 0))[:3] + [{"type": "respin", "respins": 0, "landed": [], "accumulated": 0.5}],  # money shrank
])
def test_a_counter_that_does_not_behave_is_a_mismatch(steps) -> None:
    assert _rows(steps)["RJ-12"].verdict is Verdict.MISMATCH


def test_every_recorded_hold_and_win_round_passes() -> None:
    seen = bad = 0
    for path in (BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence").glob("*/*/frames.jsonl"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "respin" not in text and "updateHoldWinSpins" not in text:
            continue
        findings = analyse(path)[0]
        seen += 1
        bad += sum(f.id.startswith("RJ-12") for f in findings)
    assert seen >= 10 and bad == 0
