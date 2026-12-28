"""RJ-6 on a real natural free-spin round (GLIFO.EXE Lighthouse: 8 spins, +5, +3, total 12.85 at bet 0.5)."""

import copy
from decimal import Decimal
from pathlib import Path

import pytest

from common.config import parse_initial_state
from common.frames import read_frames
from common.verdicts import Verdict
from config_check.facts import check_observed_wins
from frame_decoder.decoder import decode_all, pair_acks
from round_checker.checker import check_round

FIXTURE = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples" / "frames_glifo_freespins_2026-12-22.jsonl"


@pytest.fixture(scope="module")
def capture():
    exchanges = pair_acks(decode_all(read_frames(FIXTURE)))
    initial = next(e for e in exchanges if e.request.event == "initial_state")
    config = parse_initial_state(initial.ack.data[0]["data"])
    spins = [e for e in exchanges if e.request.event == "spin"]
    return config, spins


def _bonus(capture):
    config, spins = capture
    spin = copy.deepcopy(spins[-1])
    return config, spin, spin.ack.data[0]["data"]


def _steps(data: dict, kind: str) -> list[dict]:
    return [s for s in data["round"]["state"] if s["type"] == kind]


def _rj6(config, spin) -> dict:
    return {f.id: f for f in check_round(spin, None, config, None) if f.id.startswith("RJ-6")}


def test_a_board_that_does_not_fit_the_grid_is_not_counted_as_clean_by_RJ_11(capture):
    config, spin, data = _bonus(capture)
    data["round"]["state"][0]["board"] = data["round"]["state"][0]["board"][:1]

    found = {f.id: f for f in check_round(spin, None, config, None)}

    assert found["RJ-11"].verdict is Verdict.NOT_OBSERVED


def test_the_real_bonus_passes_the_three_free_spin_rules(capture):
    config, spin, data = _bonus(capture)

    findings = _rj6(config, spin)

    assert {key: f.verdict for key, f in findings.items()} == dict.fromkeys(("RJ-6a", "RJ-6b", "RJ-6c"), Verdict.MATCH)
    assert findings["RJ-6a"].expected == "8, 13, 16"
    assert findings["RJ-6b"].actual == "16"
    assert findings["RJ-6c"].expected == "12.85"


def test_a_wrong_number_of_awarded_spins_fails_RJ_6a(capture):
    config, spin, data = _bonus(capture)
    _steps(data, "freeSpinRetrigger")[0]["totalFs"] = 14

    assert _rj6(config, spin)["RJ-6a"].verdict is Verdict.MISMATCH


def test_a_free_spin_that_was_awarded_but_not_played_fails_RJ_6b(capture):
    config, spin, data = _bonus(capture)
    data["round"]["state"].remove(_steps(data, "updateFreeSpin")[-1])

    assert _rj6(config, spin)["RJ-6b"].verdict is Verdict.MISMATCH


def test_a_bonus_total_that_is_not_the_sum_of_its_wins_fails_RJ_6c(capture):
    config, spin, data = _bonus(capture)
    data["win"] = 12.9

    assert _rj6(config, spin)["RJ-6c"].verdict is Verdict.MISMATCH


def test_a_scatter_count_the_config_does_not_price_is_not_observed(capture):
    config, spin, data = _bonus(capture)
    step = _steps(data, "freeSpinTrigger")[0]
    step["positions"] = step["positions"] * 2

    assert _rj6(config, spin)["RJ-6a"].verdict is Verdict.NOT_OBSERVED


def test_a_capped_round_does_not_compare_the_sum(capture):
    config, spin, data = _bonus(capture)
    data["maxWinReached"] = True

    assert _rj6(config, spin)["RJ-6c"].verdict is Verdict.NOT_OBSERVED


def test_a_round_without_free_spins_keeps_the_single_not_observed_row(capture):
    config, spins = capture

    findings = _rj6(config, spins[0])

    assert list(findings) == ["RJ-6b"] and findings["RJ-6b"].verdict is Verdict.NOT_OBSERVED


def test_ways_wins_are_recomputed_from_the_board_and_three_are_over_the_rules(capture):
    """Golden case (findings file, A): in three wins one reel holds both the symbol and a multiplier wild, the game
    multiplies every way; rules.fs.sum multiplies only the ways through the wild."""
    config, spins = capture

    findings = check_observed_wins(spins, config)

    assert len(findings) == 19
    wrong = [(Decimal(f.expected), Decimal(f.actual)) for f in findings if f.verdict is Verdict.MISMATCH]
    assert wrong == [(Decimal("0.9"), Decimal("1.2")), (Decimal("0.15"), Decimal("0.2")), (Decimal("3.3"), Decimal("6"))]
    assert all(f.verdict is Verdict.MATCH for f in findings if Decimal(f.expected) == Decimal(f.actual))


def test_the_ways_and_multiplier_written_in_the_win_entry_change_nothing(capture):
    config, spin, data = _bonus(capture)
    before = [(f.verdict, f.expected) for f in check_observed_wins([spin], config)]
    for step in _steps(data, "winInfo"):
        for win in step["wins"]:
            win["meta"].update(ways=999, multiplier=999)

    assert [(f.verdict, f.expected) for f in check_observed_wins([spin], config)] == before


def test_a_ways_win_that_pays_less_than_the_board_says_is_a_mismatch(capture):
    config, spin, data = _bonus(capture)
    before = sum(f.verdict is Verdict.MISMATCH for f in check_observed_wins([spin], config))
    win = next(w for s in _steps(data, "winInfo") for w in s["wins"] if w["meta"]["multiplier"] == 1)
    win["win"] = float(Decimal(str(win["win"])) / 2)

    assert sum(f.verdict is Verdict.MISMATCH for f in check_observed_wins([spin], config)) == before + 1


def test_a_ways_win_without_a_board_is_not_observed(capture):
    config, spin, data = _bonus(capture)
    data["round"]["state"] = [s for s in data["round"]["state"] if s["type"] != "reveal"]

    findings = check_observed_wins([spin], config)

    assert findings and all(f.verdict is Verdict.NOT_OBSERVED for f in findings)
