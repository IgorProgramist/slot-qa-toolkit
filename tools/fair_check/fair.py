"""Provably fair, as far as a recorded run can show it (T25, REL-9).

The game announces the SHA-256 of its server seed before the bet (`initial_state.player.serverSeedHash`) and every
spin answer carries it with a client seed and a nonce. These checks say: the announced hash was the one used, it did
not change inside the series, the nonce counted up by one and the client seed stayed. The server seed itself is only
revealed when a gamble closes; then its hash is compared. The outcome of a spin cannot be recomputed from this data.
"""

from __future__ import annotations

import hashlib

from common.verdicts import Finding, Verdict
from frame_decoder.decoder import Exchange

SOURCE = "frames"
HIDDEN = "R"  # how the recording writes a redacted value: never equal to anything


def _known(value: object) -> object:
    return None if value == HIDDEN else value


def _data(exchange: Exchange) -> dict:
    envelope = exchange.ack.data[0] if exchange.ack is not None and isinstance(exchange.ack.data, list) and exchange.ack.data else None
    data = envelope.get("data") if isinstance(envelope, dict) else None
    return data if isinstance(data, dict) else {}


def _finding(key: str, holds: bool | None, expected: str, actual: str, note: str = "") -> Finding:
    verdict = Verdict.NOT_OBSERVED if holds is None else Verdict.MATCH if holds else Verdict.MISMATCH
    return Finding(key, verdict, expected, actual, SOURCE, note)


def _revealed(exchanges: list[Exchange]) -> list[Finding]:
    findings = []
    gambles: dict[str, str] = {}  # a gamble has its own seed: {cashoutId: the hash announced with the win}
    for exchange in exchanges:
        data = _data(exchange)
        gamble = data.get("gamble")
        if exchange.request.event == "spin" and isinstance(gamble, dict) and _known(gamble.get("serverSeedHash")):
            gambles[str(gamble.get("cashoutId"))] = gamble["serverSeedHash"]
        seed, announced = data.get("serverSeed"), data.get("serverSeedHash")
        if exchange.request.event != "gamble_cashout" or seed is None:
            continue
        cashout = data.get("cashoutId")
        # A gamble is held to its own hash only: the spin series has another seed, the reply cannot vouch for itself.
        expected = None if cashout is None else gambles.get(str(cashout))
        kept = data.get("serverSeedSha256")  # written by the capture before it redacts the seed
        if not expected or (seed == HIDDEN and not kept):
            findings.append(_finding("FAIR revealed seed", None, str(announced), "not recorded", "the seed is redacted or no spin of this recording offered this gamble"))
            continue
        digest = kept if seed == HIDDEN else hashlib.sha256(str(seed).encode()).hexdigest()
        holds = digest == expected  # the cashout may already name the next hash
        findings.append(_finding("FAIR revealed seed", holds, expected, digest, "SHA-256 of the revealed seed"))
    return findings


def check_fairness(exchanges: list[Exchange]) -> list[Finding]:
    answered = [_data(e) for e in exchanges if e.request.event == "spin" and _data(e).get("round")]
    spins = [_data(e).get("fair") for e in exchanges if e.request.event == "spin"]
    spins = [fair for fair in spins if isinstance(fair, dict) and fair.get("serverSeedHash")]
    findings = _revealed(exchanges)
    if not spins:
        if answered:  # no fair data at all is a finding to show, not a clean silence
            findings.append(_finding("FAIR data on every bet", None, "every bet", f"{len(answered)} of {len(answered)} without fair data"))
        return findings
    without = sum(1 for data in answered if not (isinstance(data.get("fair"), dict) and data["fair"].get("serverSeedHash")))
    if without:
        findings.append(_finding("FAIR data on every bet", None, "every bet", f"{without} of {len(answered)} without fair data"))
    initial = next((_data(e) for e in exchanges if e.request.event == "initial_state" and e.ack is not None), {})
    player = initial.get("player", {})
    first = spins[0]
    announced, used = _known(player.get("serverSeedHash")), _known(first["serverSeedHash"])
    findings.append(_finding("FAIR announced hash", None if not announced or not used else announced == used,
                             str(announced), str(first["serverSeedHash"]), "announced before the first bet"))
    hashes = [known for fair in spins if (known := _known(fair["serverSeedHash"]))]
    same = len(set(hashes)) == 1 if hashes else None
    findings.append(_finding("FAIR same hash in the series", same, "1 hash", f"{len(set(hashes))} hashes over {len(hashes)} bets"))
    nonces = [fair.get("nonce") for fair in spins]
    counted = None if len(nonces) < 2 or any(not isinstance(n, int) for n in nonces) else nonces == list(range(nonces[0], nonces[0] + len(nonces)))
    findings.append(_finding("FAIR nonce", counted, "one more for each bet", ", ".join(map(str, nonces[:10]))))
    seed = _known(player.get("clientSeed"))
    seeds = [_known(fair.get("clientSeed")) for fair in spins]
    same = None if not seed or None in seeds else all(used_seed == seed for used_seed in seeds)
    findings.append(_finding("FAIR client seed", same, str(seed), str(first.get("clientSeed"))))
    return findings
