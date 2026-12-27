"""Every recorded bet is inside the limits of that recording's own config; the fact says whether min and max were tried.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, config_of, run_one, spin_answers  # noqa: E402

BUG = "generic"


def check(slot: Slot) -> Result:
    bets, seen_min, seen_max, wrong, first, limits = 0, False, False, [], None, None
    for frames, exchanges in slot.recorded:
        config = config_of(exchanges)
        if config is None:
            continue
        for data in spin_answers(exchanges):
            if data.get("bet") is None or not (bet := Decimal(str(data["bet"]))):
                continue
            mode = str(data.get("mode"))
            top = config.buy_max_bet.get(mode, config.bet_max)
            bets += 1
            limits = (config.bet_min, config.bet_max)
            seen_min |= bet == config.bet_min
            seen_max |= bet == config.bet_max
            if not config.bet_min <= bet <= top:
                first = first or frames.parent
                wrong.append(f"{frames.parent.name}: bet {bet} (mode {mode}, limits {config.bet_min}..{top})")
    if not bets:
        return Result("not_run", "no bet was recorded")
    if wrong:
        return Result("fail", f"{len(wrong)} of {bets} bets outside: {'; '.join(wrong[:3])}", slot.relative(first))
    low, high = limits
    tried = f"min {low} {'seen' if seen_min else 'not seen'}, max {high} {'seen' if seen_max else 'not seen'}"
    return Result("pass", f"{bets} of {bets} bets inside the limits; {tried}", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
