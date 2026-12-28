"""BUG-02 for a mathematician: every recorded GLIFO free-spin bonus under both readings of rules.fs.sum.

    py -3.14 -I -X utf8 tools/qa_tools/two_readings.py [<out.md>]

Reading A: a way takes the multipliers of the wilds in it. Reading B: the win of a symbol takes the multipliers of all
wilds on its paid reels, which is what the game does. Money is recounted from the recorded boards.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
BASE = TOOLS.parent
sys.path[:0] = [str(TOOLS), str(TOOLS / "report_build")]

import json  # noqa: E402

from common.config import parse_initial_state  # noqa: E402
from config_check.facts import _ways_factor, _win_steps  # noqa: E402
from full import _captures, _spins, _state, read_initial_data  # noqa: E402

OUT = BASE / "tools/testdata/testing" / "bug02_two_readings.md"


@dataclass(frozen=True)
class Bonus:
    capture: str
    seq: int
    paid: Decimal
    expected_a: Decimal
    expected_b: Decimal
    over_a: Decimal  # the sum of the wins paid above reading A


def rows(captures: list[Path]) -> list[Bonus]:
    found = []
    for path in captures:
        config = parse_initial_state(read_initial_data(path))
        for spin in _spins(path):
            if not any(step.get("type") == "freeSpinTrigger" for step in _state(spin)):
                continue
            bet = Decimal(str(spin.ack.data[0]["data"]["bet"]))
            paid = a = b = over = Decimal(0)
            for _, _, board, win in _win_steps(spin):
                pay = config.paytable.get(win["symbol"], {}).get(win["kind"])
                if pay is None or not board:
                    continue
                actual = Decimal(str(win["win"]))
                expected = [pay * bet * _ways_factor(board, config.grid_rows, win["symbol"], win["kind"], whole)[0]
                            for whole in (False, True)]
                paid, a, b = paid + actual, a + expected[0], b + expected[1]
                over += max(actual - expected[0], Decimal(0))
            found.append(Bonus(path.parent.name, spin.ack.seq, paid, a, b, over))
    return found


def glifo_captures() -> list[Path]:
    """Every recording of the two GLIFO games that holds a spin."""
    evidence = "tools/testdata/deployment/report/evidence"
    return _captures([f"{evidence}/{slot}/*/frames.jsonl" for slot in ("slot_glifo", "slot_glifo_lighthouse")], BASE)


def table(bonuses: list[Bonus]) -> str:
    lines = ["| Запис | Спін | Заплачено | Прочитання А | Прочитання Б | Понад А |", "|---|---|---|---|---|---|"]
    lines += [f"| {b.capture} | {b.seq} | {b.paid:.2f} | {b.expected_a:.2f} | {b.expected_b:.2f} | {b.over_a:.2f} |"
              for b in bonuses]
    over_a = sum(b.over_a > 0 for b in bonuses)
    off_b = sum(b.paid != b.expected_b for b in bonuses)
    summary = (f"Бонусів: {len(bonuses)}. За прочитанням А гра переплатила в {over_a} з них на "
               f"{sum((b.over_a for b in bonuses), Decimal(0)):.2f} USD. За прочитанням Б не зійшлося бонусів: {off_b}.")
    return "\n".join(["# BUG-02: два прочитання правила про множники Wild", "",
                      "Прочитання А: множники тільки тих Wild, що на шляху. Прочитання Б: усіх Wild на оплачених барабанах.",
                      "Обидві гри GLIFO. Те, що гра рахує за Б, видно з цих виплат; у правилах цього прямо не сказано.",
                      "", summary, "", *lines, ""])


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else OUT
    bonuses = rows(glifo_captures())
    out.write_text(table(bonuses), encoding="utf-8")
    print(table(bonuses).splitlines()[5])
    return 1 if any(b.paid != b.expected_b for b in bonuses) else 0  # reading B no longer explains the game


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
