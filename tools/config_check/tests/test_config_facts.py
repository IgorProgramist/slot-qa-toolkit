from decimal import Decimal
from pathlib import Path

import pytest

from common.config import parse_initial_state
from common.frames import read_frames
from common.verdicts import Verdict
from config_check.facts import check_observed_wins, config_facts
from frame_decoder.decoder import decode_all, pair_acks
from round_checker.tests.mutants import mutate_ack, real_round


def _win_info(data: dict) -> dict:
    return next(step for step in data["round"]["state"] if step["type"] == "winInfo")


def test_milk_runners_facts_table() -> None:
    _, _, config, _ = real_round()
    facts = config_facts(config)
    assert facts["lines"] == 24
    assert facts["grid"] == "4x4"
    assert facts["bet_limits.min"] == Decimal("0.1")
    assert facts["bet_limits.max"] == Decimal("10.0")
    assert facts["bet_limits.step"] == Decimal("0.1")
    assert facts["bet_limits.default"] == Decimal("0.5")
    assert facts["paytable.H1.3"] == Decimal("6") and facts["paytable.H1.4"] == Decimal("12")
    assert facts["paytable.L3.3"] == Decimal("0.2")
    assert facts["free_spins.3"] == 10 and facts["free_spins.4"] == 15
    assert facts["retrigger.3"] == 5 and facts["retrigger.4"] == 7
    assert facts["buy.bonus_standard"] == Decimal("20") and facts["buy.bonus_luxury"] == Decimal("60")
    assert facts["max_win"] == Decimal("10000") and facts["max_multiplier"] == Decimal("1000")
    assert facts["rtp"] == 0.96


def test_every_paytable_cell_is_a_fact_and_money_is_decimal() -> None:
    _, _, config, _ = real_round()
    facts = config_facts(config)
    cells = {f"paytable.{symbol}.{n}" for symbol, pays in config.paytable.items() for n in pays}
    assert cells <= set(facts) and len(cells) >= 10
    assert all(isinstance(facts[key], Decimal) for key in cells)


def test_non_uniform_grid_is_spelled_out() -> None:
    _, _, config, _ = real_round()
    facts = config_facts(type(config)(**{**config.__dict__, "grid_rows": [3, 4, 4, 3]}))
    assert facts["grid"] == "4x3/4/4/3"


def test_observed_L3_win_matches_paytable() -> None:
    """The real spin (seq 36) pays 0.1 on bet 0.5: the L3 three-of-a-kind pay 0.2 x bet 0.5."""
    spin, _, config, _ = real_round()
    findings = check_observed_wins([spin], config)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.verdict is Verdict.MATCH
    assert "L3" in finding.id and finding.source == "spin ACK seq 36"
    assert finding.expected == "0.10" or Decimal(finding.expected) == Decimal("0.1")


def test_observed_win_off_by_one_cent_is_mismatch() -> None:
    spin, _, config, _ = real_round()
    seeded = mutate_ack(spin, lambda data: _win_info(data)["wins"][0].update(win=0.11))
    finding = check_observed_wins([seeded], config)[0]
    assert finding.verdict is Verdict.MISMATCH
    assert Decimal(finding.actual) == Decimal("0.11")


@pytest.mark.parametrize("update", [{"symbol": "S"}, {"kind": 5}], ids=["symbol_not_in_paytable", "kind_not_in_paytable"])
def test_win_that_the_paytable_cannot_judge_is_not_observed(update: dict) -> None:
    spin, _, config, _ = real_round()
    seeded = mutate_ack(spin, lambda data: _win_info(data)["wins"][0].update(update))
    finding = check_observed_wins([seeded], config)[0]
    assert finding.verdict is Verdict.NOT_OBSERVED and finding.note


@pytest.mark.parametrize("key", ["lineMultiplier", "multiplier", "globalMult"])
def test_a_line_multiplier_claimed_by_the_server_is_not_trusted(key: str) -> None:
    """Review finding 1: the server's own multiplier cannot confirm the server's own win."""
    spin, _, config, _ = real_round()

    def double(data: dict) -> None:
        win = _win_info(data)["wins"][0]
        win["win"] = 0.2
        win["meta"][key] = 2

    finding = check_observed_wins([mutate_ack(spin, double)], config)[0]

    assert finding.verdict is Verdict.NOT_OBSERVED and "multiplier 2" in finding.note


def test_spin_without_win_info_or_ack_gives_no_findings() -> None:
    spin, _, config, _ = real_round()
    no_wins = mutate_ack(spin, lambda data: data["round"].update(state=[s for s in data["round"]["state"] if s["type"] != "winInfo"]))
    assert check_observed_wins([no_wins], config) == []
    assert check_observed_wins([type(spin)(spin.request, None)], config) == []


@pytest.mark.parametrize("change", [lambda data: data.pop("bet"), lambda data: data.update(round=None)])
def test_a_rejected_spin_does_not_stop_the_report(change) -> None:
    """A refused bet (no balance, a server error) answers without data: the case a tester most wants to read."""
    spin, _, config, _ = real_round()
    assert check_observed_wins([mutate_ack(spin, change)], config) == []


def test_several_wins_in_one_spin_each_get_a_finding() -> None:
    spin, _, config, _ = real_round()

    def add_second(data: dict) -> None:
        wins = _win_info(data)["wins"]
        wins.append({"symbol": "H1", "kind": 4, "win": 6.0, "positions": [], "meta": {"lineIndex": 1}})

    findings = check_observed_wins([mutate_ack(spin, add_second)], config)
    assert [f.verdict for f in findings] == [Verdict.MATCH, Verdict.MATCH]  # 12 x 0.5 = 6.0, no line multiplier means 1


def test_a_ways_slot_has_a_ways_fact_and_no_lines_fact() -> None:
    _, _, config, _ = real_round()
    ways = type(config)(**{**config.__dict__, "paylines": None, "ways": 256})
    facts = config_facts(ways)
    assert "lines" not in facts and facts["ways"] == 256


def test_a_paid_win_with_no_way_on_the_board_stays_flagged_and_says_to_check_the_board() -> None:
    """Reviewer G2 and the check of its fix: money for nothing is never hidden, and the row does not pretend to know."""
    lines = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples" / "frames_glifo_freespins_2026-12-22.jsonl"
    exchanges = pair_acks(decode_all(read_frames(lines)))
    spin = next(e for e in exchanges if e.request.event == "spin" and e.ack is not None and e.ack.seq == 99)
    initial = next(e for e in exchanges if e.request.event == "initial_state" and e.ack is not None)
    config = parse_initial_state(initial.ack.data[0]["data"])
    for step in spin.ack.data[0]["data"]["round"]["state"]:
        if step["type"] == "reveal":
            step["board"][0] = [{"name": "ZZ"} for _ in step["board"][0]]

    findings = check_observed_wins([spin], config)

    assert findings and {f.verdict for f in findings} == {Verdict.MISMATCH}
    assert all("no way of this symbol on the recounted board" in f.note and "check" in f.note for f in findings)
