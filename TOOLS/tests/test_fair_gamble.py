"""A gamble has its own server seed, announced with the win it gambles (Milk)."""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.verdicts import Verdict  # noqa: E402
from fair_check.fair import _revealed, check_fairness  # noqa: E402
from frame_decoder.decoder import Decoded, Exchange  # noqa: E402

SERIES, GAMBLE = "a" * 64, hashlib.sha256(b"gamble-seed").hexdigest()


def _exchange(event: str, asked: dict, answered: dict) -> Exchange:
    return Exchange(Decoded(1, "out", "4", "2", "/slot", 1, event, [asked], ""), Decoded(2, "in", "4", "3", "/slot", 1, None, [{"data": answered}], ""))


def _rounds(revealed: str) -> list[Exchange]:
    spin = {"fair": {"serverSeedHash": SERIES}, "gamble": {"cashoutId": "C1", "serverSeedHash": GAMBLE}}
    cashout = {"cashoutId": "C1", "serverSeed": "R", "serverSeedSha256": revealed}
    return [_exchange("spin", {}, spin), _exchange("gamble_cashout", {"cashoutId": "C1"}, cashout)]


def test_the_seed_of_a_gamble_is_held_to_the_hash_announced_for_that_gamble() -> None:
    [finding] = _revealed(_rounds(GAMBLE))

    assert finding.verdict is Verdict.MATCH and finding.expected == GAMBLE


def test_a_gamble_seed_that_does_not_match_its_own_hash_is_a_mismatch() -> None:
    [finding] = _revealed(_rounds("b" * 64))

    assert finding.verdict is Verdict.MISMATCH and finding.expected == GAMBLE


def test_a_gamble_nobody_offered_in_the_recording_is_not_judged_against_the_spin_seed() -> None:
    spin = {"fair": {"serverSeedHash": SERIES}}
    cashout = {"cashoutId": "C9", "serverSeed": "R", "serverSeedSha256": GAMBLE}

    [finding] = _revealed([_exchange("spin", {}, spin), _exchange("gamble_cashout", {"cashoutId": "C9"}, cashout)])

    assert finding.verdict is Verdict.NOT_OBSERVED


def test_a_cashout_without_an_id_is_not_judged_against_any_other_hash() -> None:
    spin = {"fair": {"serverSeedHash": SERIES}}
    cashout = {"serverSeed": "R", "serverSeedSha256": SERIES, "serverSeedHash": SERIES}

    [finding] = _revealed([_exchange("spin", {}, spin), _exchange("gamble_cashout", {}, cashout)])

    assert finding.verdict is Verdict.NOT_OBSERVED


def test_redacted_hashes_of_a_series_prove_nothing_about_it() -> None:
    spins = [_exchange("spin", {}, {"fair": {"serverSeedHash": "R", "nonce": n, "clientSeed": "c"}, "round": {}}) for n in (1, 2)]

    found = {finding.id: finding.verdict for finding in check_fairness(spins)}

    assert found["FAIR same hash in the series"] is Verdict.NOT_OBSERVED
