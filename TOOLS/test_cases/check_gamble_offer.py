"""The gamble is offered where the English rules say and nowhere else: after a winning base spin, after paid free
spins whose starting spin had a paying line, never after a bought bonus.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails

Read from the spin answers of the server. A round at the win cap and a Hold and Win round are not judged.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, config_of, run_one, spin_answers, steps_of  # noqa: E402

BUG = "BUG-11"


def _expected(data: dict, bought: bool) -> tuple[bool, str] | None:
    """(should the gamble be offered, what kind of round) or None when the rules say nothing about this round."""
    if bought:
        return False, "bought bonus"
    state = steps_of(data)
    kinds = [step.get("type") for step in state]
    if "holdWinTrigger" in kinds or data.get("maxWinReached") or not data.get("win"):
        return None
    if "freeSpinTrigger" in kinds:
        before = state[: kinds.index("freeSpinTrigger")]
        line = any(step.get("type") == "winInfo" and step.get("totalWin") for step in before)
        return (True, "paid free spins") if line else None
    return True, "winning base spin"


def check(slot: Slot) -> Result:
    if not slot.data:
        return Result("not_run", "no initial_state was recorded")
    enabled = bool((slot.data.get("game") or {}).get("gambleEnabled"))
    checked, offers, wrong, first = 0, 0, [], None
    for frames, exchanges in slot.recorded:
        config = config_of(exchanges)
        if config is None:
            continue
        for data in spin_answers(exchanges):
            offered = data.get("gamble") is not None
            offers += offered
            expected = _expected(data, str(data.get("mode")) not in ("base", *config.ante))
            if expected is None:
                continue
            checked += 1
            if offered != (expected[0] and enabled):
                first = first or frames.parent
                wrong.append(f"{frames.parent.name}: {expected[1]} {'with' if offered else 'without'} a gamble")
    if not enabled and not offers:
        return Result("not_applicable", "the gamble is off in the config and no answer offered one")
    if not checked:
        return Result("not_run", "no recorded round the gamble rules speak about")
    if wrong:
        return Result("fail", f"{len(wrong)} of {checked} rounds: {'; '.join(wrong[:3])}", slot.relative(first))
    return Result("pass", f"{checked} of {checked} rounds offer the gamble as the rules say", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
