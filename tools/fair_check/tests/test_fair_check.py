"""T25 / REL-9: what a recorded run proves about provably fair play, and what it cannot."""

import hashlib
from pathlib import Path

from common.frames import read_frames
from common.verdicts import Verdict
from fair_check.fair import check_fairness
from frame_decoder.decoder import decode_all, pair_acks
from round_checker.tests.mutants import mutate_ack

SAMPLE = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples" / "frames_glifo_freespins_2026-12-22.jsonl"


def exchanges():
    return pair_acks(decode_all(read_frames(SAMPLE)))


def verdicts(findings) -> dict[str, Verdict]:
    return {f.id: f.verdict for f in findings}


def changed(event: str, index: int, mutate) -> list:
    """The recorded run with one answer of `event` changed."""
    found, seen = [], 0
    for exchange in exchanges():
        if exchange.request.event == event and exchange.ack is not None:
            if seen == index:
                exchange = mutate_ack(exchange, mutate)
            seen += 1
        found.append(exchange)
    return found


def test_no_fair_data_on_any_bet_is_said_not_passed_over():
    bare = [mutate_ack(e, lambda data: data.pop("fair", None)) if e.request.event == "spin" and e.ack is not None else e
            for e in exchanges()]

    assert verdicts(check_fairness(bare))["FAIR data on every bet"] is Verdict.NOT_OBSERVED


def test_the_recorded_series_keeps_the_announced_hash_and_counts_up():
    found = verdicts(check_fairness(exchanges()))

    assert found["FAIR announced hash"] is Verdict.MATCH
    assert found["FAIR same hash in the series"] is Verdict.MATCH
    assert found["FAIR nonce"] is Verdict.MATCH
    assert found["FAIR client seed"] is Verdict.MATCH


def test_a_hash_that_is_not_the_announced_one_is_a_mismatch():
    found = verdicts(check_fairness(changed("spin", 0, lambda data: data["fair"].update(serverSeedHash="0" * 64))))

    assert found["FAIR announced hash"] is Verdict.MISMATCH


def test_a_repeated_nonce_or_a_swapped_client_seed_is_a_mismatch():
    assert verdicts(check_fairness(changed("spin", 1, lambda data: data["fair"].update(nonce=0))))["FAIR nonce"] is Verdict.MISMATCH
    assert verdicts(check_fairness(changed("spin", 0, lambda data: data["fair"].update(clientSeed="x"))))["FAIR client seed"] is Verdict.MISMATCH


def test_one_bet_cannot_show_that_the_nonce_counts_up():
    one = [e for e in exchanges() if e.request.event != "spin"] + [next(e for e in exchanges() if e.request.event == "spin")]

    assert verdicts(check_fairness(one))["FAIR nonce"] is Verdict.NOT_OBSERVED


def test_a_revealed_server_seed_is_hashed_and_a_redacted_one_is_not_judged():
    seed = "a" * 64
    announced = hashlib.sha256(seed.encode()).hexdigest()

    def gamble(value: str) -> list:
        """The win offered for a gamble, with the hash of its own seed, then the cashout that reveals the seed."""
        import dataclasses
        from frame_decoder.decoder import Exchange
        first = next(e for e in exchanges() if e.request.event == "spin")

        def answered(event: str, data: dict):
            return Exchange(dataclasses.replace(first.request, event=event),
                            dataclasses.replace(first.ack, data=[{"event": event, "data": data}]))

        offer = {"gamble": {"cashoutId": "C1", "serverSeedHash": announced}}
        return [answered("spin", offer), answered("gamble_cashout", {"cashoutId": "C1", "serverSeed": value})]

    assert verdicts(check_fairness(gamble(seed)))["FAIR revealed seed"] is Verdict.MATCH
    assert verdicts(check_fairness(gamble("b" * 64)))["FAIR revealed seed"] is Verdict.MISMATCH
    assert verdicts(check_fairness(gamble("R")))["FAIR revealed seed"] is Verdict.NOT_OBSERVED


def test_a_run_without_bets_says_nothing_about_fairness():
    assert check_fairness([e for e in exchanges() if e.request.event != "spin"]) == []


def test_two_redacted_hashes_are_not_two_equal_hashes():
    hidden = changed("spin", 0, lambda data: data["fair"].update(serverSeedHash="R", clientSeed="R"))
    hidden = [mutate_ack(e, lambda data: data["player"].update(serverSeedHash="R", clientSeed="R"))
              if e.request.event == "initial_state" and e.ack is not None else e for e in hidden]

    found = verdicts(check_fairness(hidden))

    assert found["FAIR announced hash"] is Verdict.NOT_OBSERVED and found["FAIR client seed"] is Verdict.NOT_OBSERVED
