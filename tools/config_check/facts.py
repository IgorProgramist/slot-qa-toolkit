"""Config facts of a slot and the check of observed line wins against its paytable.

The config comes from the game's own `initial_state`, so it is NOT an independent PAR sheet (D-019).
Grid geometry is deliberately not checked: the config grid is 4 reels x rows [4,4,4,4], but a reveal
array has 6 cells and `winInfo` positions do not fit `paylines` (UNRESOLVED, see STATE.md and TODO).
"""

import itertools
from decimal import Decimal

from common.config import GameConfig
from common.verdicts import Finding, Verdict
from compare.compare import compare_facts
from frame_decoder.decoder import Exchange

# Their rules multiply the symbol's whole win by the summed wilds (PT_FS_4), not each way through them.
_SYMBOL_SUM_GAMES = frozenset({"Joker 256 Ways"})
_SERVER_MULTIPLIERS = ("lineMultiplier", "multiplier", "globalMult")


def config_facts(config: GameConfig) -> dict[str, object]:
    """Flat fact table; the keys are the field names the rules-text extraction uses (T10)."""
    rows = config.grid_rows
    grid = f"{config.grid_reels}x{rows[0]}" if len(set(rows)) == 1 else f"{config.grid_reels}x{'/'.join(map(str, rows))}"
    facts: dict[str, object] = {
        "grid": grid,
        "bet_limits.min": config.bet_min,
        "bet_limits.max": config.bet_max,
        "bet_limits.step": config.bet_step,
        "bet_limits.default": config.bet_default,
        "max_win": config.max_win,
        "max_multiplier": config.max_multiplier,
        "rtp": config.rtp,
    }
    if config.paylines is not None:
        facts["lines"] = len(config.paylines)
    if config.ways is not None:
        facts["ways"] = config.ways
    for symbol, pays in config.paytable.items():
        for count, pay in pays.items():
            facts[f"paytable.{symbol}.{count}"] = pay
    for count, spins in config.free_spins.items():
        facts[f"free_spins.{count}"] = spins
    for count, spins in config.retrigger.items():
        facts[f"retrigger.{count}"] = spins
    for mode, cost in config.buy.items():
        facts[f"buy.{mode}"] = cost
    for mode, cost in config.ante.items():
        facts[f"ante.{mode}"] = cost
    return facts


def _win_steps(spin: Exchange) -> list[tuple[int, int, list | None, dict]]:
    """(ACK seq, step index, board on screen, win entry) for every win of every `winInfo` step in the spin ACK."""
    board, found = None, []
    for index, step in enumerate((_spin_data(spin).get("round") or {}).get("state", [])):
        if step.get("type") == "reveal":
            board = step.get("board")
        elif step.get("type") == "winInfo":
            found += [(spin.ack.seq, index, board, win) for win in step.get("wins", [])]
    return found


def _visible(board: list, rows: list[int]) -> list[list[dict]]:
    """Each reel carries padding cells above and below; only the middle `rows` cells are on screen."""
    return [reel[(len(reel) - count) // 2 :][:count] for reel, count in zip(board, rows)]


def _ways_factor(board: list, rows: list[int], symbol: str, kind: int, whole: bool = False) -> tuple[int, int]:
    """(sum of the factors of the winning ways, number of ways), read from the board alone.

    Rules of GLIFO.EXE (rules.ways, rules.fs.sum): reel 1 must show the symbol, and a way pays x the sum of the
    multipliers of the wilds in it (x1 without one). When reel 1 shows both the symbol and a wild, the path of wilds
    only is counted too: the game pays it ("a wild on reel 1 only adds ways"), although rules.ways.symbol also says
    that a way made only of wilds does not pay (a wording question for the team, findings file, section E).
    """
    reels = [[cell for cell in reel if cell["name"] == symbol or cell.get("wild")] for reel in _visible(board, rows)[:kind]]
    if len(reels) < kind or not any(cell["name"] == symbol for cell in reels[0]):
        return 0, 0
    ways = list(itertools.product(*reels))
    if whole:
        total = sum(c["multiplier"] for reel in reels for c in reel if c.get("wild") and c.get("multiplier", 1) > 1)
        return len(ways) * (total or 1), len(ways)
    return sum(sum(c["multiplier"] for c in way if c.get("wild") and c.get("multiplier", 1) > 1) or 1 for way in ways), len(ways)


def check_observed_wins(spins: list[Exchange], config: GameConfig) -> list[Finding]:
    """Each observed win must equal paytable[symbol][kind] x bet (x the ways factor recomputed from the board).

    A multiplier that only the server states cannot confirm the server's win: such a line win is `not_observed`.
    """
    findings: list[Finding] = []
    for spin in spins:
        stated = _spin_data(spin).get("bet")
        if stated is None:
            continue  # a refused bet or no answer: there is no win to check, and the report must still be built
        bet = Decimal(str(stated))
        for seq, step, board, win in _win_steps(spin):
            symbol, kind = win["symbol"], win["kind"]
            finding_id = f"WIN {symbol}x{kind} seq {seq} step {step}"
            source = f"spin ACK seq {seq}"
            pay = config.paytable.get(symbol, {}).get(kind)
            actual = Decimal(str(win["win"]))

            def not_observed(expected: str, note: str) -> None:
                findings.append(Finding(finding_id, Verdict.NOT_OBSERVED, expected, str(actual), source, note))

            if pay is None:
                if config.symbols and symbol not in config.symbols:
                    findings.append(Finding(finding_id, Verdict.MISMATCH, "a symbol of the config", symbol, source,
                                            "the game pays a symbol its config does not have"))
                    continue
                not_observed("n/a", f"{symbol} x{kind} is not in the config paytable (a scatter or a longer line)")
                continue
            expected, note = pay * bet, f"paytable {pay} x bet {bet}"
            if config.ways is not None:
                if not board:
                    not_observed("n/a", "no reveal board before this win")
                    continue
                whole = config.game in _SYMBOL_SUM_GAMES
                factor, ways = _ways_factor(board, config.grid_rows, symbol, kind, whole)
                how = "on the symbol's whole win" if whole else "per way"
                expected, note = expected * factor, f"{note} x {factor} ({ways} ways on the board, wild multipliers summed {how})"
                if not ways:  # money for no way is never hidden, and the recount may be the one that is wrong
                    note = "no way of this symbol on the recounted board: check the board reading before reporting it as a bug"
            else:
                claimed = next((v for k in _SERVER_MULTIPLIERS if (v := win.get("meta", {}).get(k, 1)) != 1), None)
                if claimed is not None:
                    not_observed(str(expected), f"the server states a multiplier {claimed}; nothing else confirms it")
                    continue
            verdict = Verdict.MATCH if actual == expected else Verdict.MISMATCH
            findings.append(Finding(finding_id, verdict, str(expected), str(actual), source, note))
    return findings


def _spin_data(spin: Exchange) -> dict:
    envelope = spin.ack.data[0] if spin.ack is not None and isinstance(spin.ack.data, list) and spin.ack.data else None
    data = envelope.get("data") if isinstance(envelope, dict) else None
    return data if isinstance(data, dict) else {}


def _played(config: GameConfig, spins: list[Exchange]) -> list[Finding]:
    """A feature of the config that no captured spin used is `not_observed`: the table says what was not tried."""
    modes = [_spin_data(s).get("mode") for s in spins]
    # A free-spin round carries freeSpinTrigger, updateFreeSpin, freeSpinEnd: any step type with "free" counts.
    free = sum(
        any("free" in str(step.get("type", "")).lower() for step in _spin_data(s).get("round", {}).get("state", []))
        for s in spins
    )
    wanted = [("free_spins", free)] if config.free_spins else []
    wanted += [(f"buy.{mode}", modes.count(mode)) for mode in config.buy]
    return [
        Finding(
            f"played {key}",
            Verdict.MATCH if count else Verdict.NOT_OBSERVED,
            "played at least once",
            str(count),
            "captured spins",
            "" if count else "never seen in the captured spins",
        )
        for key, count in wanted
    ]


def build_fact_table(config: GameConfig, rules_facts: dict[str, object], spins: list[Exchange]) -> list[Finding]:
    """Every config fact against the rules text, then every feature against what was actually played."""
    return compare_facts(rules_facts, config_facts(config)) + _played(config, spins)


def check_second_sources(data: dict, spins: list[Exchange]) -> list[Finding]:
    """The game states several numbers twice; the two places must agree. `data` is the initial_state data."""
    game = data["game"]
    math, settings, limits = game["math"], game["settings"], game["betLimits"]
    fair = _spin_data(spins[0]).get("fair", {}) if spins else {}
    pairs: list[tuple[str, object, object, str]] = [
        ("SRC build", math.get("build"), fair.get("artifactMath"), "math.build vs spin fair.artifactMath"),
        ("SRC rtp", math.get("rtp"), settings.get("rtp"), "math.rtp vs settings.rtp"),
        ("SRC max_win", limits.get("maxWin"), settings.get("maxWin"), "betLimits.maxWin vs settings.maxWin"),
    ]
    if fair.get("rtp") is not None:
        pairs.append(("SRC rtp spin", math.get("rtp"), fair["rtp"], "math.rtp vs spin fair.rtp"))
    costs = {m["name"]: m.get("cost") for m in game.get("modes", [])}
    for bonus in settings.get("bonusGames") or []:
        for offer in bonus.get("buy") or []:
            mode = offer.get("mode")
            pairs.append((f"SRC buy.{mode}", costs.get(mode), offer.get("cost"), "modes.cost vs bonusGames.buy.cost"))
    findings = []
    for key, first, second, source in pairs:
        if first is None or second is None:
            verdict = Verdict.NOT_OBSERVED
        else:
            verdict = Verdict.MATCH if first == second else Verdict.MISMATCH
        findings.append(Finding(key, verdict, None if first is None else str(first), None if second is None else str(second), source))
    return findings
