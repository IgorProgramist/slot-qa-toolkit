import dataclasses
import json
from decimal import Decimal
from pathlib import Path

import pytest

from common.verdicts import Finding, Verdict
from frame_decoder.decoder import Exchange
from round_checker.checker import balance_after_round, check_round
from round_checker.tests.mutants import (
    mutate_ack,
    mutate_request,
    real_round,
    with_numbers,
    without_ack,
)

GOLDEN = json.loads((Path(__file__).parent / "golden_real_round.json").read_text(encoding="utf-8"))
ALL_IDS = [entry["id"] for entry in GOLDEN]


def _by_id(findings: list[Finding]) -> dict[str, Finding]:
    return {f.id: f for f in findings}


def _mismatches(findings: list[Finding]) -> set[str]:
    return {f.id for f in findings if f.verdict is Verdict.MISMATCH}


def _check(spin: Exchange, finished: Exchange | None, config, before, after=None) -> list[Finding]:
    return check_round(spin, finished, config, before, after)


def test_real_round_passes_every_rule_it_can_check() -> None:
    """One round in the fixture; its round_finished ACK carries no balance, so RJ-5b is not_observed."""
    spin, finished, config, before = real_round()
    findings = _check(spin, finished, config, before)
    assert [{"id": f.id, "verdict": f.verdict.value} for f in findings] == GOLDEN
    assert not _mismatches(findings)
    for finding in findings:
        assert finding.source and finding.expected is not None and finding.actual is not None
        if finding.verdict is Verdict.NOT_OBSERVED:
            assert finding.note, f"{finding.id} not_observed must say why"


def test_rj2_is_not_observed_on_the_real_round() -> None:
    spin, finished, config, before = real_round()
    assert _by_id(_check(spin, finished, config, before))["RJ-2"].verdict is Verdict.NOT_OBSERVED


@pytest.mark.parametrize("currency, verdict", [("USD", Verdict.MATCH), ("EUR", Verdict.MISMATCH)])
def test_rj2_compares_a_currency_when_a_frame_has_one(currency: str, verdict: Verdict) -> None:
    spin, finished, config, before = real_round()
    spin = mutate_ack(spin, lambda data: data.update(currency=currency))
    assert _by_id(_check(spin, finished, config, before))["RJ-2"].verdict is verdict


def test_rj5b_matches_a_balance_after_the_round_built_from_the_real_stake_and_win() -> None:
    spin, finished, config, before = real_round()
    after = before - Decimal("0.5") + Decimal("0.1")
    findings = _check(spin, finished, config, before, after)
    assert _by_id(findings)["RJ-5b"].verdict is Verdict.MATCH
    assert not _mismatches(findings)


@pytest.mark.parametrize("mode, stake, verdict", [
    ("base", 0.5, Verdict.MATCH), ("base", 1.0, Verdict.MISMATCH),
    ("bonus_standard", 10.0, Verdict.MATCH), ("bonus_standard", 9.5, Verdict.MISMATCH),
    ("no_such_mode", 0.5, Verdict.NOT_OBSERVED),
])
def test_rj3b_the_stake_is_the_bet_times_the_cost_of_the_mode(mode: str, stake: float, verdict: Verdict) -> None:
    """A wrong price would pass the balance rule: the balance only has to match the stake the server states."""
    spin, finished, config, before = real_round()
    findings = _check(with_numbers(spin, bet=0.5, stake=stake, mode=mode), finished, config, before)
    assert _by_id(findings)["RJ-3b"].verdict is verdict


@pytest.mark.parametrize("stake, verdict", [(0.75, Verdict.MATCH), (0.5, Verdict.MISMATCH)])
def test_rj3b_knows_the_price_of_an_ante_spin(stake: float, verdict: Verdict) -> None:
    spin, finished, config, before = real_round()
    config = dataclasses.replace(config, ante={"ante": Decimal("1.5")})
    findings = _check(with_numbers(spin, bet=0.5, stake=stake, mode="ante"), finished, config, before)
    assert _by_id(findings)["RJ-3b"].verdict is verdict


def test_rj3b_does_not_price_a_free_bet() -> None:
    spin, finished, config, before = real_round()
    spin = mutate_ack(spin, lambda data: data.update(stake=0))
    assert _by_id(_check(spin, finished, config, before))["RJ-3b"].verdict is Verdict.NOT_OBSERVED


def test_rj10_adds_every_win_step_not_only_the_first() -> None:
    spin, finished, config, before = real_round()

    def two_steps(data: dict) -> None:
        first = next(s for s in data["round"]["state"] if s.get("type") == "winInfo")
        data["round"]["state"].append(dict(first))
        data["win"] = first["totalWin"] * 2

    assert _by_id(_check(mutate_ack(spin, two_steps), finished, config, before))["RJ-10"].verdict is Verdict.MATCH


def test_rj10_the_round_pays_what_its_win_steps_add_up_to() -> None:
    spin, finished, config, before = real_round()
    spin = mutate_ack(spin, lambda data: data.update(win=data["win"] + 0.1))
    assert _by_id(_check(spin, finished, config, before))["RJ-10"].verdict is Verdict.MISMATCH


@pytest.mark.parametrize("change", [
    lambda data: data["round"]["state"].append({"type": "holdWinTrigger"}),
    lambda data: data.update(maxWinReached=True),
    lambda data: data["round"].pop("state"),
])
def test_rj10_stays_silent_where_the_win_is_not_only_line_wins(change) -> None:
    """Hold&Win pays by its own steps and a capped round is cut: neither is a payout bug."""
    spin, finished, config, before = real_round()
    spin = mutate_ack(spin, change)
    assert _by_id(_check(spin, finished, config, before))["RJ-10"].verdict is Verdict.NOT_OBSERVED


def test_bet_0_3_is_on_a_0_1_step() -> None:
    """Decimal, not float: 0.3 / 0.1 is 2.9999999999999996 in float."""
    spin, finished, config, before = real_round()
    findings = _check(with_numbers(spin, bet=0.3), finished, config, before)
    assert _by_id(findings)["RJ-3"].verdict is Verdict.MATCH


@pytest.mark.parametrize(
    "bet, mode, verdict",
    [
        (0.1, "base", Verdict.MATCH),  # min
        (10.0, "base", Verdict.MATCH),  # max
        (0.35, "base", Verdict.MISMATCH),  # off the 0.1 step
        (0.05, "base", Verdict.MISMATCH),  # below min
        (10.5, "base", Verdict.MISMATCH),  # above max
        (8.3, "bonus_luxury", Verdict.MATCH),  # highest bet on the 0.1 step under the mode cap 8.33
        (8.33, "bonus_luxury", Verdict.MISMATCH),  # the cap value itself is off the 0.1 step (cause of the first red run)
        (8.4, "bonus_luxury", Verdict.MISMATCH),  # above the mode cap
        (9.0, "bonus_luxury", Verdict.MISMATCH),
    ],
)
def test_rj3_bet_limits_step_and_mode_cap(bet: float, mode: str, verdict: Verdict) -> None:
    spin, finished, config, before = real_round()
    findings = _check(with_numbers(spin, bet=bet, mode=mode), finished, config, before)
    assert _by_id(findings)["RJ-3"].verdict is verdict


def test_missing_balance_before_is_not_observed_not_crash() -> None:
    """Review Focus: a restored bonus round has no known balance before the spin."""
    spin, finished, config, _ = real_round()
    by_id = _by_id(_check(spin, finished, config, None))
    assert by_id["RJ-5a"].verdict is Verdict.NOT_OBSERVED
    assert by_id["RJ-5b"].verdict is Verdict.NOT_OBSERVED
    assert by_id["RJ-4"].verdict is Verdict.MATCH


def test_double_credit_fails_RJ_5b_only() -> None:
    spin, finished, config, before = real_round()
    doubled = before - Decimal("0.5") + Decimal("0.1") * 2
    assert _mismatches(_check(spin, finished, config, before, doubled)) == {"RJ-5b"}


def test_win_450_vs_500_style_fails_RJ_4_only() -> None:
    """Rules say bet x multiplier; the frame pays a different win (the x500 vs x450 style bug)."""
    spin, finished, config, before = real_round()
    seeded = with_numbers(spin, win=0.15)  # 0.5 x 0.2 = 0.1 expected
    after = before - Decimal("0.5") + Decimal("0.15")
    assert _mismatches(_check(seeded, finished, config, before, after)) == {"RJ-4", "RJ-10"}  # the win steps still add up to the true win


def test_cap_breach_fails_RJ_4_and_RJ_8() -> None:
    spin, finished, config, before = real_round()
    seeded = with_numbers(spin, bet=10.0, stake=10.0, win=15000.0, multiplier=1500.0, balance=24991.15, max_win_reached=False)
    after = before - Decimal("10") + Decimal("15000")
    assert _mismatches(_check(seeded, finished, config, before, after)) == {"RJ-4", "RJ-8", "RJ-10"}


def test_cap_reached_with_the_flag_set_is_clean() -> None:
    spin, finished, config, before = real_round()
    seeded = with_numbers(spin, bet=10.0, stake=10.0, win=10000.0, multiplier=1000.0, balance=24991.15, max_win_reached=True)
    after = before - Decimal("10") + Decimal("10000")
    assert not _mismatches(_check(seeded, finished, config, before, after))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.update(bonusSecret=1),
        lambda data: data["fair"].update(extra="x"),
        lambda data: data["player"].update(vip=True),
        lambda data: data["round"].update(hidden=0),
    ],
    ids=["top", "fair", "player", "round"],
)
def test_unknown_field_fails_RJ_9(mutate) -> None:
    spin, finished, config, before = real_round()
    findings = _check(mutate_ack(spin, mutate), finished, config, before)
    assert _mismatches(findings) == {"RJ-9"}
    assert "unknown field" in _by_id(findings)["RJ-9"].note


@pytest.mark.parametrize(
    "mutate_finished, verdict",
    [(lambda d: d.update(ulid="OTHER"), Verdict.MISMATCH), (lambda d: None, Verdict.MATCH)],
)
def test_rj1_ulid_must_agree_across_request_ack_and_round_finished(mutate_finished, verdict: Verdict) -> None:
    spin, finished, config, before = real_round()
    finished = mutate_request(finished, mutate_finished)
    assert _by_id(_check(spin, finished, config, before))["RJ-1"].verdict is verdict


def test_rj1_ack_ulid_differs_from_request() -> None:
    spin, finished, config, before = real_round()
    spin = mutate_ack(spin, lambda data: data.update(ulid="OTHER"))
    assert "RJ-1" in _mismatches(_check(spin, finished, config, before))


def test_rj1_without_round_finished_compares_the_two_other_legs() -> None:
    spin, _, config, before = real_round()
    finding = _by_id(_check(spin, None, config, before))["RJ-1"]
    assert finding.verdict is Verdict.MATCH and "round_finished" in finding.note


def test_spin_without_ack_is_not_observed_not_crash() -> None:
    spin, finished, config, before = real_round()
    findings = _check(without_ack(spin), finished, config, before)
    assert {f.id for f in findings} == set(ALL_IDS)
    assert all(f.verdict is Verdict.NOT_OBSERVED for f in findings if f.id != "RJ-3")
    assert _by_id(findings)["RJ-3"].verdict is Verdict.MATCH  # the request alone carries bet and mode


def test_missing_fields_in_the_ack_are_not_observed() -> None:
    spin, finished, config, before = real_round()
    seeded = mutate_ack(spin, lambda data: (data.pop("win"), data.pop("stake"), data["player"].pop("balance")))
    by_id = _by_id(_check(seeded, finished, config, before))
    assert by_id["RJ-4"].verdict is Verdict.NOT_OBSERVED
    assert by_id["RJ-5a"].verdict is Verdict.NOT_OBSERVED
    assert by_id["RJ-5b"].verdict is Verdict.NOT_OBSERVED


@pytest.mark.parametrize(
    "bet, multiplier, win, verdict, note",
    [
        (0.33, 0.3, 0.1, Verdict.MATCH, "rounded"),  # 0.099 rounds to 0.10 at precision 2: not silent
        (0.33, 0.3, 0.12, Verdict.MISMATCH, ""),
    ],
)
def test_rj4_rounding_to_the_bet_precision_is_reported(bet: float, multiplier: float, win: float, verdict: Verdict, note: str) -> None:
    spin, finished, config, before = real_round()
    seeded = with_numbers(spin, bet=bet, stake=bet, win=win, multiplier=multiplier)
    finding = _by_id(_check(seeded, finished, config, before))["RJ-4"]
    assert finding.verdict is verdict and note in finding.note


def test_balance_after_round_is_the_next_spin_ack_balance_plus_its_stake() -> None:
    """Two synthetic rounds: round 1 before 100, stake 1, win 2 -> 101 after round_finished."""
    spin, _, _, _ = real_round()
    round_two = with_numbers(spin, bet=1.0, stake=1.0, balance=100.0)  # ack balance is after round 2's stake
    assert balance_after_round(round_two) == Decimal("101.0")
    assert balance_after_round(None) is None
    assert balance_after_round(without_ack(round_two)) is None
    assert balance_after_round(mutate_ack(round_two, lambda d: d.pop("stake"))) is None


def test_non_numeric_money_value_is_not_observed_not_crash() -> None:
    spin, finished, config, before = real_round()
    seeded = mutate_ack(spin, lambda data: data.update(win="abc"))
    assert _by_id(_check(seeded, finished, config, before))["RJ-4"].verdict is Verdict.NOT_OBSERVED


def test_rj1_with_fewer_than_two_ulid_legs_is_not_observed() -> None:
    spin, _, config, before = real_round()
    spin = mutate_request(spin, lambda data: data.pop("ulid"))
    assert _by_id(_check(spin, None, config, before))["RJ-1"].verdict is Verdict.NOT_OBSERVED


def test_rj1_round_finished_ack_with_data_adds_no_note() -> None:
    spin, finished, config, before = real_round()
    answered = Exchange(finished.request, dataclasses.replace(finished.ack, data=[{"event": "round_finished", "data": {"balance": 1}}]))
    finding = _by_id(_check(spin, answered, config, before))["RJ-1"]
    assert finding.verdict is Verdict.MATCH and finding.note == ""


def test_rj3_without_any_bet_is_not_observed() -> None:
    spin, finished, config, before = real_round()
    spin = mutate_request(mutate_ack(spin, lambda data: data.pop("bet")), lambda data: data.pop("bet"))
    assert _by_id(_check(spin, finished, config, before))["RJ-3"].verdict is Verdict.NOT_OBSERVED


def test_malformed_payload_shapes_do_not_crash() -> None:
    spin, finished, config, before = real_round()
    broken = Exchange(dataclasses.replace(spin.request, data=["spin"]), dataclasses.replace(spin.ack, data=[]))
    findings = _check(broken, finished, config, before)
    assert [f.id for f in findings] == ALL_IDS
    assert not _mismatches(findings)


def test_rj6b_is_not_observed_until_a_free_spin_round_is_captured() -> None:
    spin, finished, config, before = real_round()
    finding = _by_id(_check(spin, finished, config, before))["RJ-6b"]
    assert finding.verdict is Verdict.NOT_OBSERVED and "free-spin" in finding.note


def test_a_zero_stake_round_has_no_bet_limits_to_check() -> None:
    """Reviewer H4: a free bet costs nothing."""
    spin, finished, config, before = real_round()

    findings = {f.id: f for f in _check(with_numbers(spin, bet=0.5, stake=0, mode="freebet"), finished, config, before)}

    assert findings["RJ-3"].verdict is not Verdict.MISMATCH
    zero = {f.id: f for f in _check(with_numbers(spin, bet=0, stake=0), finished, config, before)}
    assert zero["RJ-3"].verdict is Verdict.NOT_OBSERVED
