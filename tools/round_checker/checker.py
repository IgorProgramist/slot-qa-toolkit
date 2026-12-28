"""Round invariants (the RJ rules) for one spin (field map: tools/testdata/testing/round_json_checks.md).

Money is `Decimal(str(x))`, never float equality. Balance invariant is TWO-STEP: the spin ACK balance is
`before - stake`; the win is credited at `round_finished`, so the balance after it is
`before - stake + win` (RJ-5b), read from the next spin ACK by `balance_after_round`.
A rule that cannot see its inputs gives `not_observed` with the reason, never a crash or a false mismatch.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

from common.config import GameConfig
from common.verdicts import Finding, Verdict
from frame_decoder.decoder import Exchange

# Keys of the spin ACK `data` seen in the real frame (fixture seq 36); a new key is a finding (RJ-9).
# The RJ-9 allow-list grows only through a dated fixture plus a test.
ALLOWED_KEYS: dict[str, frozenset[str] | None] = {
    "ulid": None,
    "bet": None,
    "stake": None,
    "mode": None,
    "win": None,
    "maxWinReached": None,
    "round": frozenset({"simulation", "multiplier", "state"}),
    "fair": frozenset({"serverSeedHash", "clientSeed", "nonce", "artifactMath", "volatility", "rtp"}),
    "player": frozenset({"balance", "freeBetsBalance"}),
    "free_bets": frozenset({"freeBetsId", "remainingBets", "value", "remainingTime", "currency"}),
    "gamble": frozenset({"cashoutId", "attempt", "maxAttempts", "serverSeedHash"}),
}


@dataclass(frozen=True)
class _Round:
    request: dict
    ack: dict | None
    finished_ulid: str | None
    finished_has_ack_data: bool
    finished_seen: bool
    config: GameConfig
    before: Decimal | None
    after: Decimal | None
    source: str
    free_before: Decimal | None = None  # the free bet winnings collected before this round
    free_left_before: Decimal | None = None  # the free bets not yet played before this round


Rule = Callable[[_Round], Finding]


def _dec(mapping: dict | None, *path: str) -> Decimal | None:
    node: object = mapping
    for key in path:
        node = node.get(key) if isinstance(node, dict) else None
    if isinstance(node, bool) or not isinstance(node, (int, float, str)):
        return None
    try:
        return Decimal(str(node))
    except ArithmeticError:
        return None


def _finding(rule: str, r: _Round, verdict: Verdict, expected: object, actual: object, note: str = "") -> Finding:
    return Finding(id=rule, verdict=verdict, expected=str(expected), actual=str(actual), source=r.source, note=note)


def _not_observed(rule: str, r: _Round, why: str) -> Finding:
    return _finding(rule, r, Verdict.NOT_OBSERVED, "n/a", "n/a", why)


def _verdict(ok: bool) -> Verdict:
    return Verdict.MATCH if ok else Verdict.MISMATCH


def _cap(config: GameConfig, bet: Decimal) -> Decimal:
    """Win cap = min(maxWin, maxMultiplier x bet) until checked at two bets (D-019)."""
    return min(config.max_win, config.max_multiplier * bet)


def _rj1(r: _Round) -> Finding:
    if r.ack is None:
        return _not_observed("RJ-1", r, "no spin ACK")
    legs = {"request": r.request.get("ulid"), "ack": r.ack.get("ulid"), "round_finished": r.finished_ulid}
    present = {name: ulid for name, ulid in legs.items() if ulid is not None}
    notes = []
    if not r.finished_seen:
        notes.append("round_finished not observed")
    elif not r.finished_has_ack_data:
        notes.append("round_finished ACK carries no data (that leg is not observed)")
    if len(present) < 2:
        return _not_observed("RJ-1", r, "fewer than two ulid legs present")
    return _finding("RJ-1", r, _verdict(len(set(present.values())) == 1), "one ulid", present, "; ".join(notes))


def _rj2(r: _Round) -> Finding:
    currency = r.ack.get("currency") if r.ack else None
    if currency is None:
        return _not_observed("RJ-2", r, "the spin ACK has no currency field; it lives only in game.currency")
    return _finding("RJ-2", r, _verdict(currency == r.config.currency), r.config.currency, currency)


def _rj3(r: _Round) -> Finding:
    bet = _dec(r.ack, "bet")
    bet = bet if bet is not None else _dec(r.request, "bet")
    if bet is None:
        return _not_observed("RJ-3", r, "no bet in the request or the ACK")
    for key, asked, taken in (("bet", _dec(r.request, "bet"), _dec(r.ack, "bet")),
                              ("mode", r.request.get("mode"), (r.ack or {}).get("mode"))):
        if asked is not None and taken is not None and asked != taken:
            return _finding("RJ-3", r, Verdict.MISMATCH, asked, taken, f"the server took another {key} than the client asked")
    if bet == 0:
        return _not_observed("RJ-3", r, "a zero bet (free bet): no bet limits apply")
    mode = (r.ack or {}).get("mode") or r.request.get("mode")
    config = r.config
    top = config.buy_max_bet.get(str(mode), config.bet_max)
    ok = config.bet_min <= bet <= top and bet % config.bet_step == 0
    return _finding("RJ-3", r, _verdict(ok), f"{config.bet_min}..{top} step {config.bet_step}", bet, f"mode {mode}")


def _rj3b(r: _Round) -> Finding:
    """The price itself: RJ-5a only says the balance fell by the stake the server states."""
    bet, stake = _dec(r.ack, "bet"), _dec(r.ack, "stake")
    if bet is None or stake is None:
        return _not_observed("RJ-3b", r, "bet or stake missing in the spin ACK")
    if stake == 0:
        return _not_observed("RJ-3b", r, "a zero stake (free bet): no price applies")
    mode = str((r.ack or {}).get("mode") or r.request.get("mode"))
    cost = Decimal(1) if mode == "base" else r.config.buy.get(mode, r.config.ante.get(mode))
    if cost is None:
        return _not_observed("RJ-3b", r, f"the config has no cost for mode {mode}")
    return _finding("RJ-3b", r, _verdict(stake == bet * cost), bet * cost, stake, f"mode {mode}: bet x cost {cost}")


def _rj4(r: _Round) -> Finding:
    bet, win, multiplier = _dec(r.ack, "bet"), _dec(r.ack, "win"), _dec(r.ack, "round", "multiplier")
    if bet is None or win is None or multiplier is None:
        return _not_observed("RJ-4", r, "bet, win or round.multiplier missing in the spin ACK")
    product = bet * multiplier
    quantum = Decimal(1).scaleb(-r.config.bet_precision)
    rounded = {product.quantize(quantum, rounding=mode) for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN)}
    cap = _cap(r.config, bet)
    problems = []
    notes = []
    if win == product:
        pass
    elif win in rounded:
        notes.append(f"rounded to {r.config.bet_precision} decimals")
    else:
        problems.append("win differs from bet x multiplier")
    if win > cap:
        problems.append(f"win above the cap {cap}")
    verdict = _verdict(not problems)
    return _finding("RJ-4", r, verdict, f"{product} (cap {cap})", win, "; ".join(problems or notes))


def _rj5a(r: _Round) -> Finding:
    balance, stake = _dec(r.ack, "player", "balance"), _dec(r.ack, "stake")
    if r.before is None or balance is None or stake is None:
        return _not_observed("RJ-5a", r, "balance before the spin, ACK balance or stake unknown")
    if _is_free(r.ack):
        return _finding("RJ-5a", r, _verdict(balance == r.before), r.before, balance, "after a free bet: the balance does not move")
    expected = r.before - stake
    return _finding("RJ-5a", r, _verdict(balance == expected), expected, balance, "after spin: before - stake")


def _rj5b(r: _Round) -> Finding:
    stake, win = _dec(r.ack, "stake"), _dec(r.ack, "win")
    if r.before is None or stake is None or win is None:
        return _not_observed("RJ-5b", r, "balance before the spin, stake or win unknown")
    if r.after is None:
        return _not_observed("RJ-5b", r, "no balance after round_finished (its ACK has no data; a next spin is needed)")
    if _is_free(r.ack):
        payout = free_bet_payout(r.ack)
        if payout is None:
            return _not_observed("RJ-5b", r, "the free bet winnings are unknown")
        return _finding("RJ-5b", r, _verdict(r.after == r.before + payout), r.before + payout, r.after,
                        "after a free bet: nothing until the last one, then all their winnings")
    expected = r.before - stake + win
    return _finding("RJ-5b", r, _verdict(r.after == expected), expected, r.after, "after round_finished: before - stake + win")


def _rj6a(r: _Round, awards: list[dict]) -> Finding:
    """Each award step states the total so far; the config says what that many scatters give."""
    totals: list[int] = []
    for index, step in enumerate(awards):
        table = r.config.free_spins if index == 0 else r.config.retrigger
        positions = step.get("positions")
        scatters = len(positions) if isinstance(positions, list) else 0
        if scatters not in table:
            return _not_observed("RJ-6a", r, f"the config has no free-spin award for {scatters} scatters")
        totals.append((totals[-1] if totals else 0) + table[scatters])
    stated = [step.get("totalFs") for step in awards]
    expected, actual = ", ".join(map(str, totals)), ", ".join(map(str, stated))
    return _finding("RJ-6a", r, _verdict(stated == totals), expected, actual, "awarded free spins: config vs the round")


def _rj6c(r: _Round, steps: list[dict]) -> Finding:
    if (r.ack or {}).get("maxWinReached"):
        return _not_observed("RJ-6c", r, "the round hit the win cap: the sum of the wins is cut")
    wins = [_dec(step, "totalWin") for step in steps if step.get("type") == "winInfo"]
    final = next((_dec(step, "amount") for step in reversed(steps) if step.get("type") == "finalWin"), None)
    win = _dec(r.ack, "win")
    if final is None or win is None or None in wins:
        return _not_observed("RJ-6c", r, "a win amount is missing in the round steps")
    total = sum(wins, Decimal(0))
    return _finding("RJ-6c", r, _verdict(total == final == win), total, win, f"sum of winInfo vs finalWin {final} vs data.win")


def _rj6(r: _Round) -> list[Finding]:
    """Free spins of one round; a round without a trigger has the single row RJ-6b `not_observed`."""
    state = ((r.ack or {}).get("round") or {}).get("state") or []
    steps = [step for step in state if isinstance(step, dict)]
    awards = [step for step in steps if step.get("type") in ("freeSpinTrigger", "freeSpinRetrigger")]
    if not awards or awards[0].get("type") != "freeSpinTrigger":
        return [_not_observed("RJ-6b", r, "no free-spin trigger in this round")]
    played = sum(step.get("type") == "updateFreeSpin" for step in steps)
    awarded = awards[-1].get("totalFs")
    if (r.ack or {}).get("maxWinReached") and isinstance(awarded, int) and played < awarded:
        counter = _not_observed("RJ-6b", r, "the round hit the win cap: the bonus is cut")
    else:
        counter = _finding("RJ-6b", r, _verdict(played == awarded), awarded, played, "free spins played vs awarded")
    return [_rj6a(r, awards), counter, _rj6c(r, steps)]


HOLD_WIN_STEPS = frozenset({"holdWinTrigger", "holdWinStart", "respin", "prizeWinInfo"})


def _rj10(r: _Round) -> Finding:
    """Every round, not only free spins: the round pays what its win steps add up to."""
    state = ((r.ack or {}).get("round") or {}).get("state")
    steps = [step for step in state if isinstance(step, dict)] if isinstance(state, list) else []
    if not steps:
        return _not_observed("RJ-10", r, "no round steps in the spin ACK")
    if r.ack.get("maxWinReached"):
        return _not_observed("RJ-10", r, "the round hit the win cap: the sum of the wins is cut")
    for step in steps:
        parts = [_dec(win, "win") for win in step.get("wins") or []] if step.get("type") == "winInfo" else []
        stated = _dec(step, "totalWin")
        if parts and stated is not None and None not in parts and sum(parts, Decimal(0)) != stated:
            return _finding("RJ-10", r, Verdict.MISMATCH, sum(parts, Decimal(0)), stated, "a win step pays another sum than its wins")
    if any(step.get("type") in HOLD_WIN_STEPS for step in steps):
        return _not_observed("RJ-10", r, "Hold&Win pays by its own steps, which are not summed yet")
    wins = [_dec(step, "totalWin") for step in steps if step.get("type") == "winInfo"]
    win = _dec(r.ack, "win")
    if win is None or None in wins:
        return _not_observed("RJ-10", r, "a win amount is missing")
    total = sum(wins, Decimal(0))
    return _finding("RJ-10", r, _verdict(total == win), total, win, "sum of winInfo vs data.win")


def _rj8(r: _Round) -> Finding:
    bet, win = _dec(r.ack, "bet"), _dec(r.ack, "win")
    flag = r.ack.get("maxWinReached") if r.ack else None
    if bet is None or win is None or not isinstance(flag, bool):
        return _not_observed("RJ-8", r, "bet, win or maxWinReached missing in the spin ACK")
    cap = _cap(r.config, bet)
    reached = win >= cap
    return _finding("RJ-8", r, _verdict(flag == reached), f"maxWinReached {reached} (win {win}, cap {cap})", f"maxWinReached {flag}")


def _rj9(r: _Round) -> Finding:
    if r.ack is None:
        return _not_observed("RJ-9", r, "no spin ACK")
    unknown = []
    for key, value in r.ack.items():
        if key not in ALLOWED_KEYS:
            unknown.append(key)
            continue
        nested = ALLOWED_KEYS[key]
        if nested is not None and isinstance(value, dict):
            unknown.extend(f"{key}.{sub}" for sub in value if sub not in nested)
    verdict = _verdict(not unknown)
    return _finding("RJ-9", r, verdict, "keys of the real ACK", ", ".join(unknown) or "no new keys", f"unknown field: {', '.join(unknown)}" if unknown else "")


def coin_recount(state: list) -> tuple[str, str, Verdict] | None:
    "Coin family Hold&Win: the listed coins, the step total and the paid amount are one sum. None: nothing to recount."
    steps = {step.get("type"): step for step in state if isinstance(step, dict)}
    listed, end = steps.get("prizeWinInfo"), steps.get("holdWinEnd")
    if listed is None or end is None:
        return None
    coins = [_dec(win, "prize") for win in listed.get("wins") or []]
    total, paid = _dec(listed, "totalWin"), _dec(end, "amount")
    if not coins or None in coins or total is None or paid is None:
        return None
    added = sum(coins, Decimal(0))
    return str(added), str(paid), _verdict(added == total == paid)


def _rj13(r: _Round) -> list[Finding]:
    state = ((r.ack or {}).get("round") or {}).get("state")
    if not isinstance(state, list) or r.ack.get("maxWinReached"):
        return []
    found = coin_recount(state)
    if found is None:
        return []
    added, paid, result = found
    steps = [step for step in state if isinstance(step, dict)]
    parts = sum((_dec(step, "totalWin") or Decimal(0) for step in steps if step.get("type") == "winInfo"), Decimal(paid))
    win = _dec(r.ack, "win")
    if result is Verdict.MATCH and win is not None and win != parts:
        return [_finding("RJ-13", r, Verdict.MISMATCH, str(parts), str(win), "the round does not pay its wins plus the Hold&Win amount")]
    return [_finding("RJ-13", r, result, added, paid, "Hold&Win coins added up vs the paid amount")]


def holdwin_money(state: list, cap: Decimal) -> tuple[str, str, str] | None:
    """Santa's and Sekhmet's Hold&Win: the line wins plus every coin, times the multiplier of its cell, is the money
    of each step and of the payout; a boost coin reaches every coin. (expected, actual, what) of the first break."""
    steps = [step for step in state if isinstance(step, dict)]
    start = next((s for s in steps if s.get("type") == "holdWinStart" and "carried" in s), None)
    if start is None:
        return None
    lines = sum((_dec(s, "totalWin") or Decimal(0) for s in steps if s.get("type") == "winInfo"), Decimal(0))
    multiplier = {(m["reel"], m["row"]): m["multiplier"] for m in start.get("multipliers") or []}
    cells: dict[tuple, Decimal] = {}

    def put(coin: dict) -> tuple[str, str, str] | None:
        at = (coin["reel"], coin["row"])
        if "multiplier" in coin:  # the purple symbol: the cell pays multiplied from now on, up to x7
            summed = multiplier.get(at, 0) + coin.get("added", coin["multiplier"])
            if coin["multiplier"] != min(summed, 7):
                return f"multiplier {min(summed, 7)}", str(coin["multiplier"]), "the multiplier of a cell does not add up"
            multiplier[at] = coin["multiplier"]
        prize = _dec(coin, "prize")
        if prize is None:
            return None
        if "boosted" in coin:
            reached = {(o["reel"], o["row"]) for o in coin["boosted"]}
            others = set(cells) - {at}
            if reached != others:
                return f"{len(others)} coins boosted", str(len(reached)), "the boost does not reach every coin"
            for where in reached:
                cells[where] += prize
        cells[at] = prize
        return None

    def differs(stated: Decimal | None, what: str) -> tuple[str, str, str] | None:
        total = lines + sum((value * multiplier.get(at, 1) for at, value in cells.items()), Decimal(0))
        return None if stated == min(total, cap) else (f"{min(total, cap):f}", str(stated), what)

    first = [*(start.get("carried") or []), *(start.get("spawned") or []), *([start["boost"]] if start.get("boost") else [])]
    for coin in first:
        if broken := put(coin):
            return broken
    if broken := differs(_dec(start, "accumulated"), "the money at the start of the bonus"):
        return broken
    for number, step in enumerate((s for s in steps if s.get("type") == "respin"), 1):
        for coin in step.get("landed") or []:
            if broken := put(coin):
                return broken
        if broken := differs(_dec(step, "accumulated"), f"the money after respin {number}"):
            return broken
    final = next((s for s in steps if s.get("type") == "finalWin"), None)
    return differs(_dec(final, "amount"), "the amount paid") if final else None


def _grid_is_full(steps: list[dict]) -> bool:
    start = next(s for s in steps if s.get("type") == "holdWinStart")
    coins = [*(start.get("carried") or []), *(start.get("spawned") or []), *([start["boost"]] if start.get("boost") else []),
             *(coin for s in steps if s.get("type") == "respin" for coin in s.get("landed") or [])]
    rows = max((s["rows"] for s in steps if "rows" in s), default=0)
    return bool(rows) and len({(c["reel"], c["row"]) for c in coins if c.get("prize") is not None}) >= rows * 5


def _rj14(r: _Round) -> list[Finding]:
    state = ((r.ack or {}).get("round") or {}).get("state")
    if not isinstance(state, list) or not any(isinstance(s, dict) and s.get("type") == "holdWinStart" and "carried" in s for s in state):
        return []
    bet = _dec(r.ack, "bet")
    if bet is None:
        return [_not_observed("RJ-14", r, "no bet in the answer")]
    broken = holdwin_money(state, _cap(r.config, bet))
    if broken:
        return [_finding("RJ-14", r, Verdict.MISMATCH, *broken)]
    steps = [s for s in state if isinstance(s, dict)]
    final = next((s for s in steps if s.get("type") == "finalWin"), None)
    if final is None:
        return [_not_observed("RJ-14", r, "the bonus has no payout step")]
    win = _dec(r.ack, "win")
    if win != _dec(final, "amount"):
        return [_finding("RJ-14", r, Verdict.MISMATCH, str(final.get("amount")), str(win), "the money credited is not the payout of the bonus")]
    if _grid_is_full(steps):
        return [_not_observed("RJ-14", r, "a full grid also pays the GRAND, which is not judged")]
    return [_finding("RJ-14", r, Verdict.MATCH, "the sum of the coins", "the sum of the coins", "every step and the payout of Hold&Win add up")]


RULES: tuple[Rule, ...] = (_rj1, _rj2, _rj3, _rj3b, _rj4, _rj5a, _rj5b)
LATER_RULES: tuple[Rule, ...] = (_rj10, _rj8, _rj9)


def _payload(item: object, index: int) -> dict | None:
    data = getattr(item, "data", None)
    if isinstance(data, list) and len(data) > index and isinstance(data[index], dict):
        return data[index]
    return None


def _is_free(data: dict | None) -> bool:
    return isinstance((data or {}).get("free_bets"), dict)


def free_bet_payout(data: dict | None) -> Decimal | None:
    """What a free bet adds to the balance once it is over: nothing, or after the last one all their winnings."""
    left = _dec(data, "free_bets", "remainingBets")
    if left is None:
        return None
    if left != 0:
        return Decimal(0)
    return _dec(data, "player", "freeBetsBalance")


def _rj15(r: _Round) -> list[Finding]:
    if not _is_free(r.ack):
        return []
    left = _dec(r.ack, "free_bets", "remainingBets")
    if left is not None and r.free_left_before is not None and left != r.free_left_before - 1:
        return [_finding("RJ-15", r, Verdict.MISMATCH, str(r.free_left_before - 1), str(left), "a free bet takes one from the counter")]
    total, win = _dec(r.ack, "player", "freeBetsBalance"), _dec(r.ack, "win")
    if r.free_before is None or total is None or win is None:
        return [_not_observed("RJ-15", r, "the free bet total before or after this round is unknown")]
    expected = r.free_before + win
    return [_finding("RJ-15", r, _verdict(total == expected), str(expected), str(total), "free bet winnings add up")]


def balance_after_round(next_spin: Exchange | None) -> Decimal | None:
    """Balance after the previous `round_finished`: the next spin ACK balance plus that ACK's stake.

    The next ACK is already after its own stake, so the stake is added back. None when there is no next spin.
    """
    if next_spin is None or next_spin.ack is None:
        return None
    ack = _payload(next_spin.ack, 0)
    data = ack.get("data") if ack else None
    balance, stake = _dec(data, "player", "balance"), Decimal(0) if _is_free(data) else _dec(data, "stake")
    return None if balance is None or stake is None else balance + stake


def check_round(
    spin: Exchange,
    finished: Exchange | None,
    config: GameConfig,
    balance_before: Decimal | None,
    balance_after_finished: Decimal | None = None,
    free_before: Decimal | None = None,
    free_left_before: Decimal | None = None,
) -> list[Finding]:
    """One Finding per rule for one spin round; order is fixed (RJ-1, 2, 3, 3b, 4, 5a, 5b, 6a-c, 11, 12, 13, 14, 10, 8, 9)."""
    ack_envelope = _payload(spin.ack, 0) if spin.ack is not None else None
    ack_data = ack_envelope.get("data") if ack_envelope else None
    finished_request = _payload(finished.request, 1) if finished is not None else None
    finished_ack = _payload(finished.ack, 0) if finished is not None and finished.ack is not None else None
    ack_seq = spin.ack.seq if spin.ack is not None else "-"
    context = _Round(
        request=_payload(spin.request, 1) or {},
        ack=ack_data if isinstance(ack_data, dict) else None,
        finished_ulid=finished_request.get("ulid") if finished_request else None,
        finished_has_ack_data=bool(finished_ack and finished_ack.get("data") is not None),
        finished_seen=finished is not None,
        config=config,
        before=balance_before,
        after=balance_after_finished,
        source=f"spin seq {spin.request.seq}/{ack_seq}",
        free_before=free_before,
        free_left_before=free_left_before,
    )
    return [rule(context) for rule in RULES] + _rj6(context) + _rj11(context) + _rj12(context) + _rj13(context) + _rj14(context) + _rj15(context) + [rule(context) for rule in LATER_RULES]


def _rj12(r: _Round) -> list[Finding]:
    """Hold and Win counter, two step formats: a coin resets it, an empty respin takes one, none left ends the bonus.

    No row while it behaves. Coin positions are not compared and a full grid is assumed only where the last
    step landed a coin.
    """
    state = ((r.ack or {}).get("round") or {}).get("state") or []
    start = next((s.get("respins") for s in state if s.get("type") == "holdWinStart"), None)
    problem = _respins_left([s for s in state if s.get("type") == "respin"], start) or _respins_used(
        [s for s in state if s.get("type") == "updateHoldWinSpins"])
    return [_finding("RJ-12", r, Verdict.MISMATCH, *problem, "the respin counter of Hold and Win")] if problem else []


def _respins_left(steps: list[dict], start: int | None) -> tuple[str, str] | None:
    """Santa's and Sekhmet's: each step says how many respins are left, what landed and the money so far."""
    full = previous = start
    money = None
    for number, step in enumerate(steps, 1):
        left, landed, total = step.get("respins"), step.get("landed") or [], step.get("accumulated")
        full = left if full is None and landed else full
        if landed and full is not None and left != full:
            return f"{full} respins after a new coin", f"respin {number} leaves {left}"
        if not landed and previous is not None and left != previous - 1:
            return f"{previous - 1} respins after an empty one", f"respin {number} leaves {left}"
        if money is not None and total is not None and total < money:
            return f"at least {money} collected", f"respin {number} holds {total}"
        previous, money = left, total
    if steps and previous and not steps[-1].get("landed"):
        return "0 respins left at the end", f"{previous} left"
    return None


def _respins_used(steps: list[dict]) -> tuple[str, str] | None:
    """Christmas Coin, Glifo, Joker: each step says how many of `total` respins are used since the last new coin."""
    previous = 0
    for number, step in enumerate(steps, 1):
        used = step.get("amount")
        if used not in (0, previous + 1):
            return f"0 or {previous + 1} respins used", f"respin {number} says {used}"
        previous = used
    if steps and previous not in (0, steps[-1].get("total")):
        return f"{steps[-1].get('total')} respins used at the end", f"{previous} used"
    return None


def _rj11(r: _Round) -> list[Finding]:
    """A board with enough scatters starts the bonus (every board recorded 2026-12-22 agrees). No row while it does."""
    state = ((r.ack or {}).get("round") or {}).get("state") or []
    if not (r.config.free_spins and r.config.grid_rows and state and state[0].get("type") == "reveal"):
        return []
    board = state[0].get("board") or []
    if len(board) != len(r.config.grid_rows):
        return [_not_observed("RJ-11", r, "the board does not fit the grid")]
    scatters = sum(
        bool(cell.get("scatter"))
        for reel, rows in zip(board, r.config.grid_rows)
        for cell in reel[(len(reel) - rows) // 2 :][:rows]  # the reel strip is padded above and below the window
    )
    needed = min(r.config.free_spins)
    if scatters < needed or any(step.get("type") == "freeSpinTrigger" for step in state):
        return []
    return [_finding("RJ-11", r, Verdict.MISMATCH, "free spins start", f"{scatters} scatters, no free spins",
                     f"{needed} scatters award a bonus")]
