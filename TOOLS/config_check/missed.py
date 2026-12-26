"""Wins read from the board alone, compared with the wins the server declared (PYTANNIA_3 answer 5).

`python config_check/missed.py <evidence folder>...` prints one line per difference and a total.
A difference is a lead, not a bug: wild-only lines and wild-only ways are not judged here.
A slot whose config sends no lines and no paytable is judged by paytables.public.json, when it is listed there
(the slot id is the folder above the recording's folder).
"""

import json
import sys
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.config import GameConfig, parse_initial_state  # noqa: E402
from common.frames import read_frames  # noqa: E402
from frame_decoder.decoder import decode_all, pair_acks  # noqa: E402


@dataclass(frozen=True)
class Difference:
    kind: str  # "missed": on the board, not declared; "unexpected": declared, not on the board
    symbol: str
    length: int
    seq: int
    step: int


PUBLIC = Path(__file__).with_name("paytables.public.json")


@dataclass(frozen=True)
class LineRules:
    """One payline with the slot's own rules: it pays the best of triple, fruit-fruit-BAR and the count from reel 1."""

    grid_rows: list
    row: int
    wild: str
    bar: str
    fruits: tuple
    triples: dict
    from_left: dict  # {symbol: {count: multiplier}}

    def best(self, line: list[str]) -> tuple[str, int, Decimal] | None:
        """(symbol, length, multiplier of the bet) of the one win the line pays."""
        wins = [(symbol, 3, pay) for symbol, pay in self.triples.items() if all(n in (symbol, self.wild) for n in line)]
        first, second, third = line
        if third in (self.bar, self.wild):
            wins += [(fruit, 3, self.triples[fruit]) for fruit in self.fruits
                     if first in (fruit, self.wild) and second in (fruit, self.wild)]
        for symbol, pays in self.from_left.items():
            # a lone wild pays as itself; beside its symbol it counts as that symbol
            length = next((i for i, n in enumerate(line) if n != symbol and (n != self.wild or symbol == self.wild)), len(line))
            if length in pays and (symbol == self.wild or symbol in line[:length]):
                wins.append((symbol, length, pays[length]))
        return max(wins, key=lambda win: win[2], default=None)


def public_rules(slot: str) -> LineRules | None:
    found = json.loads(PUBLIC.read_text(encoding="utf-8")).get(slot)
    if found is None:
        return None
    return LineRules(found["grid_rows"], found["row"], found["wild"], found["bar"], tuple(found["fruits"]),
                     {name: Decimal(str(pay)) for name, pay in found["triples"].items()},
                     {name: {int(n): Decimal(str(pay)) for n, pay in pays.items()} for name, pays in found["from_left"].items()})


def _line_difference(spin, index: int, board: list, after: list, rules: LineRules) -> list[Difference]:
    """The line is compared by what it pays: the server's name for a fruit pair was never recorded."""
    line = [reel[(len(reel) - rows) // 2 + rules.row]["name"] for reel, rows in zip(board, rules.grid_rows)]
    wins = [w for s in after if s.get("type") == "winInfo" for w in s.get("wins", [])]
    best = rules.best(line)
    bet = Decimal(str(spin.ack.data[0]["data"]["bet"]))
    expected = best[2] * bet if best else Decimal(0)
    declared = sum((Decimal(str(w["win"])) for w in wins), Decimal(0))
    if expected == declared:
        return []
    if expected > declared:
        return [Difference("missed", best[0], best[1], spin.ack.seq, index)]
    return [Difference("unexpected", wins[0]["symbol"], wins[0]["kind"], spin.ack.seq, index)]


def _wild(cell: dict) -> bool:
    return bool(cell.get("wild")) or cell.get("name") == "W"  # Hold and Win slots send W without the flag


def _pays(cell: dict, symbol: str) -> bool:
    return cell.get("name") == symbol or _wild(cell)


def _line_wins(board: list, config: GameConfig) -> Counter:
    """(symbol, length, cells) per payline: the first non-wild symbol is the target, leading wilds count."""
    pads = [(len(reel) - rows) // 2 for reel, rows in zip(board, config.grid_rows)]
    found: Counter = Counter()
    for line in config.paylines or []:
        cells = [(reel, row + pads[reel]) for reel, row in enumerate(line)]
        symbols = [board[reel][row] for reel, row in cells]
        target = next((c["name"] for c in symbols if not _wild(c)), None)
        if target not in config.paytable:
            continue  # a scatter, a coin or wilds only
        length = next((i for i, c in enumerate(symbols) if not _pays(c, target)), len(symbols))
        if length in config.paytable[target]:
            found[(target, length, frozenset(cells[:length]))] += 1
    return found


def _way_wins(board: list, config: GameConfig) -> Counter:
    """(symbol, length, no cells): the symbol itself on reel 1, then the symbol or a wild on each next reel."""
    visible = [reel[(len(reel) - rows) // 2 :][:rows] for reel, rows in zip(board, config.grid_rows)]
    found: Counter = Counter()
    for symbol in config.paytable:
        if not visible or not any(c["name"] == symbol for c in visible[0]):
            continue
        length = next((i for i, reel in enumerate(visible) if not any(_pays(c, symbol) for c in reel)), len(visible))
        if length in config.paytable[symbol]:
            found[(symbol, length, frozenset())] += 1
    return found


def _declared(wins: list, ways: bool, paytable: dict) -> Counter:
    return Counter(
        (w["symbol"], w["kind"], frozenset() if ways else frozenset((p["reel"], p["row"]) for p in w["positions"]))
        for w in wins
        # a line slot pays some symbols anywhere (Minotaur B): no lineIndex in meta, not a line win
        if w["symbol"] in paytable and (ways or "meta" not in w or "lineIndex" in w["meta"])
    )


def _judgeable(config: GameConfig) -> bool:
    """A slot that states no lines and no ways, or no paytable, cannot be judged without public rules."""
    if isinstance(config, LineRules):
        return True
    return bool(config.paytable) and (config.paylines is not None or config.ways is not None)


def _rounds(spin) -> list[dict]:
    data = spin.ack.data[0] if spin.ack is not None and isinstance(spin.ack.data, list) and spin.ack.data else None
    return (((data or {}).get("data") or {}).get("round") or {}).get("state") or []


def _readable(board: list, config: GameConfig) -> bool:
    """Every reel of the grid is there and holds at least its rows."""
    return len(board) == len(config.grid_rows) and all(len(reel) >= rows for reel, rows in zip(board, config.grid_rows))


def _boards(spins: list):
    """(spin, step index, board as paid, the steps that follow) for every reveal."""
    for spin in spins:
        state = _rounds(spin)
        for index, step in enumerate(state):
            if step.get("type") != "reveal":
                continue
            after = state[index + 1 :]
            after = after[: next((i for i, s in enumerate(after) if s.get("type") == "reveal"), len(after))]
            board = step.get("board") or []
            for later in after:  # expandReels and the like send the board as it looks when paid
                board = later.get("board") or board
            yield spin, index, board, after


def checked_boards(spins: list, config: GameConfig) -> int:
    """How many boards `compare_wins` really compares: never count a skipped slot or board as clean."""
    return sum(_readable(board, config) for _, _, board, _ in _boards(spins)) if _judgeable(config) else 0


def unjudged_boards(spins: list, config: GameConfig) -> list[tuple[int, int]]:
    """(answer seq, step) of boards of a judgeable slot whose shape does not fit its grid."""
    if not _judgeable(config):
        return []
    return [(spin.ack.seq, index) for spin, index, board, _ in _boards(spins) if not _readable(board, config)]


def unknown_wins(spins: list, config: GameConfig) -> list[tuple[int, int, str]]:
    """(answer seq, step, symbol) of server wins whose symbol has no paytable row: nothing can judge them."""
    if not _judgeable(config) or not config.paytable:
        return []
    return [(spin.ack.seq, index, win["symbol"]) for spin, index, _, after in _boards(spins)
            for step in after if step.get("type") == "winInfo"
            for win in step.get("wins", []) if win["symbol"] not in config.paytable]


def compare_wins(spins: list, config: GameConfig) -> list[Difference]:
    if not _judgeable(config):
        return []
    lines = isinstance(config, LineRules)
    ways = not lines and config.ways is not None
    differences: list[Difference] = []
    for spin, index, board, after in _boards(spins):
        if not _readable(board, config):
            continue  # said by unjudged_boards, never counted as clean
        if lines:
            differences += _line_difference(spin, index, board, after, config)
            continue
        wins = [w for s in after if s.get("type") == "winInfo" for w in s.get("wins", [])]
        expected = (_way_wins if ways else _line_wins)(board, config)
        declared = _declared(wins, ways, config.paytable)
        for kind, rows in (("missed", expected - declared), ("unexpected", declared - expected)):
            differences += [Difference(kind, s, n, spin.ack.seq, index) for s, n, _ in rows.elements()]
    return differences


def load(frames: Path) -> tuple[list, GameConfig | None]:
    exchanges = pair_acks(decode_all(read_frames(frames)))
    initial = next((e for e in exchanges if e.request.event == "initial_state" and e.ack is not None), None)
    spins = [e for e in exchanges if e.request.event == "spin" and e.ack is not None]
    config = parse_initial_state(initial.ack.data[0]["data"]) if initial else None
    if config is not None and not _judgeable(config):
        config = public_rules(frames.resolve().parent.parent.name) or config
    return spins, config


def main(argv: list[str]) -> int:
    total = reveals = unchecked = 0
    for folder in argv:
        frames = Path(folder) / "frames.jsonl"
        if not frames.is_file():
            print(f"{folder}: no frames.jsonl, not checked")
            unchecked += 1
            continue
        if not frames.stat().st_size:
            print(f"{folder}: empty recording, not checked")
            unchecked += 1
            continue
        try:
            spins, config = load(frames)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:  # exit 1 means a difference, nothing else
            print(f"{folder}: cannot be read ({type(error).__name__}), not checked")
            unchecked += 1
            continue
        if config is None:
            print(f"{folder}: no initial_state, skipped")
            unchecked += 1
            continue
        found = compare_wins(spins, config)
        if not _judgeable(config):
            print(f"{folder}: no lines, ways or paytable in the config, not checked")
            unchecked += 1
        reveals += checked_boards(spins, config)
        total += len(found)
        for seq, step in unjudged_boards(spins, config):
            unchecked += 1
            print(f"{folder}: seq {seq} step {step}: the board does not fit the grid, not judged")
        for seq, step, symbol in unknown_wins(spins, config):
            unchecked += 1
            print(f"{folder}: seq {seq} step {step}: a win of {symbol}, which the paytable does not have, not judged")
        for d in found:
            print(f"{folder}: {d.kind} {d.symbol}x{d.length} seq {d.seq} step {d.step}")
    print(f"recordings={len(argv)} boards={reveals} differences={total}")
    return 1 if total else 2 if unchecked or not reveals else 0  # 2: not everything was checked, which is not "clean"


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
