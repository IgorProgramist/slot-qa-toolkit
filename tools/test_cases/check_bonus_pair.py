"""Every free-spin bonus that started also ended, in the same server answer.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, run_one, spin_answers, steps_of  # noqa: E402

BUG = "generic"


def check(slot: Slot) -> Result:
    if not slot.data:
        return Result("not_run", "no initial_state was recorded")
    if not slot.config.free_spins:
        return Result("not_applicable", "the config has no free spins")
    started, wrong, first = 0, [], None
    for frames, exchanges in slot.recorded:
        for data in spin_answers(exchanges):
            kinds = [step.get("type") for step in steps_of(data)]
            if "freeSpinTrigger" not in kinds:
                continue
            started += 1
            if "freeSpinEnd" not in kinds and not data.get("maxWinReached"):
                first = first or frames.parent
                wrong.append(f"{frames.parent.name}: free spins without an end")
    if not started:
        return Result("not_run", "no free-spin bonus was recorded")
    if wrong:
        return Result("fail", f"{len(wrong)} of {started}: {'; '.join(wrong[:3])}", slot.relative(first))
    return Result("pass", f"{started} of {started} free-spin bonuses ended", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
