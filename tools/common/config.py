"""Game config of a slot: the `data` object of the `initial_state` ACK, parsed into one typed record.

Real paths (verified on the fixture): game.currency, game.math, game.betLimits,
game.modes[], game.gambleMaxAttempts and game.settings (grid, paylines, symbols, paytable,
bonusGames[0]). All money is `Decimal(str(x))`: float equality is wrong (0.3/0.1 is 2.9999999999999996).
"""

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

# tools/common/config.py -> parents[2] is the worklog folder (ATATA QA).
FIXTURE_PATH = (
    Path(__file__).resolve().parents[2] / "tools/testdata/testing" / "real_samples" / "frames_milk_runners_2026-12-21.jsonl"
)


class ConfigError(ValueError):
    """The initial_state data lacks a field the toolkit needs."""


@dataclass(frozen=True)
class GameConfig:
    game: str
    model: str
    version: str
    build: str
    rtp: float
    currency: str
    bet_min: Decimal
    bet_max: Decimal
    bet_step: Decimal
    bet_default: Decimal
    max_win: Decimal
    max_multiplier: Decimal
    grid_reels: int
    grid_rows: list[int]
    paylines: list[list[int]] | None  # None: no lines in the config (a ways slot), never an empty list
    symbols: list[str]
    paytable: dict[str, dict[int, Decimal]]
    free_spins: dict[int, int]
    retrigger: dict[int, int]
    buy: dict[str, Decimal]
    buy_max_bet: dict[str, Decimal]
    gamble_attempts: int
    bet_precision: int = 2  # betLimits.precision, added in T2 for the RJ-4 rounding rule
    ways: int | None = None  # settings.ways of a ways slot
    ante: dict[str, Decimal] = field(default_factory=dict)  # Double Chance: a dearer base spin, not a buy


def _money(value: object) -> Decimal:
    return Decimal(str(value))


def _need(node: dict, key: str, where: str) -> object:
    try:
        return node[key]
    except (KeyError, TypeError) as error:
        raise ConfigError(f"initial_state data is missing {where}.{key}") from error


def parse_initial_state(ack_data: dict) -> GameConfig:
    """Build a GameConfig from `data` of the `initial_state` ACK."""
    game = _need(ack_data, "game", "data")
    math = _need(game, "math", "game")
    limits = _need(game, "betLimits", "game")
    settings = _need(game, "settings", "game")
    grid = _need(settings, "grid", "settings")  # None on a slot that states no geometry (slot_joker_777)
    bonus_games = settings.get("bonusGames") or []
    # By its kind, not by its place: a slot may state its Hold&Win first.
    bonus = next((b for b in bonus_games if b.get("kind") == "freeSpins"), next((b for b in bonus_games if "kind" not in b), {}))
    modes = [m for m in _need(game, "modes", "game") if m["name"] != "base"]
    antes = {str(a.get("mode")) for a in (settings.get("ante"), *(settings.get("antes") or [])) if isinstance(a, dict)}
    return GameConfig(
        game=str(game.get("title", "")),
        model=str(_need(math, "model", "game.math")),
        version=str(_need(math, "version", "game.math")),
        build=str(_need(math, "build", "game.math")),
        rtp=float(_need(math, "rtp", "game.math")),
        currency=str(_need(game, "currency", "game")),
        bet_min=_money(_need(limits, "minBet", "game.betLimits")),
        bet_max=_money(_need(limits, "maxBet", "game.betLimits")),
        bet_step=_money(_need(limits, "step", "game.betLimits")),
        bet_default=_money(_need(limits, "defaultBet", "game.betLimits")),
        max_win=_money(_need(limits, "maxWin", "game.betLimits")),
        max_multiplier=_money(_need(settings, "maxMultiplier", "game.settings")),
        grid_reels=0 if grid is None else int(_need(grid, "reels", "game.settings.grid")),
        grid_rows=[] if grid is None else [int(r) for r in _need(grid, "rows", "game.settings.grid")],
        paylines=[[int(p) for p in line] for line in settings["paylines"]] if settings.get("paylines") else None,
        symbols=[str(s["id"]) for s in _need(settings, "symbols", "game.settings") or []],
        paytable={
            str(symbol): {int(n): _money(pay) for n, pay in pays.items()}
            for symbol, pays in (_need(settings, "paytable", "game.settings") or {}).items()
        },
        free_spins={int(n): int(v) for n, v in (bonus.get("spins") or {}).items()},
        retrigger={int(n): int(v) for n, v in (bonus.get("retrigger") or {}).items()},
        buy={m["name"]: _money(m["cost"]) for m in modes if m["name"] not in antes},
        ante={m["name"]: _money(m["cost"]) for m in modes if m["name"] in antes},
        buy_max_bet={m["name"]: _money(m["maxBet"]) for m in modes},
        gamble_attempts=int(_need(game, "gambleMaxAttempts", "game")),
        bet_precision=int(_need(limits, "precision", "game.betLimits")),
        ways=int(settings["ways"]) if isinstance(settings.get("ways"), (int, float)) and not isinstance(settings.get("ways"), bool) else None,
    )
