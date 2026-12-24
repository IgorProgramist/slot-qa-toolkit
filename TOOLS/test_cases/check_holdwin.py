"""The respin counter of every recorded Hold and Win: a new coin resets it, an empty respin takes one, none left ends.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, run_one, spin_answers, steps_of  # noqa: E402
from round_checker.checker import _respins_left, _respins_used  # noqa: E402

BUG = "generic"


def check(slot: Slot) -> Result:
    if not slot.data:
        return Result("not_run", "no initial_state was recorded")
    games = ((slot.data.get("game") or {}).get("settings") or {}).get("bonusGames") or []
    if not any(game.get("kind") == "holdWin" for game in games):
        return Result("not_applicable", "the config has no Hold and Win")
    bonuses, wrong, first = 0, [], None
    for frames, exchanges in slot.recorded:
        for data in spin_answers(exchanges):
            state = steps_of(data)
            if not any(step.get("type") == "holdWinTrigger" for step in state):
                continue
            respins = [s for s in state if s.get("type") == "respin"]
            counts = [s for s in state if s.get("type") == "updateHoldWinSpins"]
            if not respins and not counts:
                continue  # no counter step: nothing of this bonus could be judged
            bonuses += 1
            start = next((step.get("respins") for step in state if step.get("type") == "holdWinStart"), None)
            problem = _respins_left(respins, start) or _respins_used(counts)
            if problem:
                first = first or frames.parent
                wrong.append(f"{frames.parent.name}: {problem[0]}, {problem[1]}")
    if not bonuses:
        return Result("not_run", "no Hold and Win bonus with a respin counter was recorded")
    if wrong:
        return Result("fail", f"{len(wrong)} of {bonuses} bonuses: {'; '.join(wrong[:3])}", slot.relative(first))
    return Result("pass", f"the respin counter is right in {bonuses} of {bonuses} bonuses", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
