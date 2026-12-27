"""The config of a slot (`data` of the initial_state ACK) judged against itself: a finding is a question to the team,
not a bug. Money is `Decimal(str(x))`, as in common/config.py."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Finding:
    code: str
    detail: str


def _money(value: object) -> Decimal:
    return Decimal(str(value))


def _limits(game: dict) -> Iterator[Finding]:
    limits = game["betLimits"]
    low, high, step = (_money(limits[key]) for key in ("minBet", "maxBet", "step"))
    listed = [_money(value) for value in limits.get("quickBets") or []]
    for key, code in (("defaultBet", "default"), ("minBet", "min"), ("maxBet", "max")):
        if listed and _money(limits[key]) not in listed:
            yield Finding(f"CFG-{code}-not-in-list", f"{key} {limits[key]} is not in quickBets")
    if listed != sorted(set(listed)) or any(not low <= value <= high for value in listed):
        yield Finding("CFG-list-order", f"quickBets are not rising inside {low}..{high}")
    sums = {key: limits[key] for key in ("minBet", "maxBet", "defaultBet")}
    sums |= {f"modes.{mode['name']}.maxBet": mode["maxBet"] for mode in game["modes"]}
    if step:
        for name, value in sums.items():
            if _money(value) % step:
                yield Finding("CFG-step", f"{name} {value} is not a multiple of step {step}")


def _ceiling(game: dict) -> Iterator[Finding]:
    """A dearer mode gets a smaller largest bet, so that cost x bet stays under one sum for every capped mode."""
    high, step = _money(game["betLimits"]["maxBet"]), _money(game["betLimits"]["step"])
    bought = [(m["name"], _money(m["cost"]), _money(m["maxBet"])) for m in game["modes"] if m["name"] != "base"]
    if not bought:
        return
    ceiling = max(cost * bet for _, cost, bet in bought)
    for name, cost, bet in bought:
        if bet < high and ceiling - cost * bet > cost * step:
            yield Finding("CFG-ceiling", f"{name}: cost {cost} x maxBet {bet} = {cost * bet}, other modes reach {ceiling}")


def _win(game: dict) -> Iterator[Finding]:
    reachable = _money(game["betLimits"]["maxBet"]) * _money(game["settings"]["maxMultiplier"])
    if _money(game["betLimits"]["maxWin"]) > reachable:
        yield Finding("CFG-max-win", f"maxWin {game['betLimits']['maxWin']} is above maxBet x maxMultiplier = {reachable}")


def _symbols(game: dict) -> Iterator[Finding]:
    settings = game["settings"]
    paytable = settings.get("paytable") or {}
    for symbol in settings.get("symbols") or []:
        if paytable and symbol["id"] not in paytable and not symbol.get("roles"):
            yield Finding("CFG-symbol-no-role", f"symbol {symbol['id']} has no pay and no role")
    for symbol, pays in paytable.items():
        ordered = [_money(pay) for _, pay in sorted(pays.items(), key=lambda item: int(item[0]))]
        if ordered != sorted(ordered):
            yield Finding("CFG-paytable-order", f"symbol {symbol} pays less for more: {pays}")


def _lines(game: dict) -> Iterator[Finding]:
    grid = game["settings"].get("grid")
    if not grid:
        return
    for number, line in enumerate(game["settings"].get("paylines") or [], start=1):
        if len(line) != grid["reels"] or any(row >= rows for row, rows in zip(line, grid["rows"], strict=False)):
            yield Finding("CFG-payline-outside", f"payline {number} {line} does not fit the grid {grid['rows']}")


def _modes(game: dict) -> Iterator[Finding]:
    settings = game["settings"]
    features = json.dumps([settings.get("ante"), settings.get("antes"), settings.get("bonusGames")])
    for mode in game["modes"]:
        if mode["name"] != "base" and f'"{mode["name"]}"' not in features:
            yield Finding("CFG-mode-no-feature", f"mode {mode['name']} has no ante and no bonus to buy")


def _present(game: dict) -> Iterator[Finding]:
    for name in ("volatility", "build", "rtp"):
        if game["math"].get(name) in (None, ""):
            yield Finding("CFG-missing", f"math.{name} is empty")


def findings(data: dict) -> list[Finding]:
    game = data["game"]
    rules = (_limits, _ceiling, _win, _symbols, _lines, _modes, _present)
    return [finding for rule in rules for finding in rule(game)]


def _shared(game: dict) -> dict[str, object]:
    """What two skins of one maths build must agree on; symbol names may differ, the pays may not."""
    return {
        "math.model": game["math"].get("model"),
        "math.rtp": game["math"].get("rtp"),
        "betLimits.minBet": game["betLimits"]["minBet"],
        "betLimits.maxBet": game["betLimits"]["maxBet"],
        "betLimits.step": game["betLimits"]["step"],
        "betLimits.quickBets": game["betLimits"].get("quickBets"),
        "modes": sorted((m["cost"], m["maxBet"]) for m in game["modes"]),
        "paytable": sorted(sorted(pays.items()) for pays in (game["settings"].get("paytable") or {}).values()),
        "paylines": game["settings"].get("paylines"),
    }


def same_build(configs: list[tuple[str, dict]]) -> list[Finding]:
    """Slots (name, data) of one build and currency must carry one config."""
    first: dict[tuple[str, str], tuple[str, dict[str, object]]] = {}
    found = []
    for name, data in configs:
        game = data["game"]
        key = (game["math"].get("build"), game.get("currency"))
        if None in key:
            continue
        shared = _shared(game)
        other_name, other = first.setdefault(key, (name, shared))
        if differing := [field for field in shared if shared[field] != other[field]]:
            found.append(Finding("CFG-same-build-differs", f"{name} and {other_name} ({key[1]}): {', '.join(differing)}"))
    return found
