"""Every recorded board counted again: the wins the game declared are all the wins on the board.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import TOOLS  # noqa: E402,F401
from common.frames import ContractError  # noqa: E402
from config_check.missed import _boards, checked_boards, compare_wins, load  # noqa: E402
from kit import Result, Slot, run_one  # noqa: E402

BUG = "generic"


def check(slot: Slot) -> Result:
    boards = differences = recorded = 0
    for frames in slot.frames:
        try:
            spins, config = load(frames)
        except (ContractError, ValueError):
            continue
        if config is None:
            continue
        count = checked_boards(spins, config)
        boards += count
        recorded += sum(1 for _ in _boards(spins))
        differences += len(compare_wins(spins, config)) if count else 0
    if not boards:
        return Result("not_run", "no board could be judged (no lines or paytable in the config)")
    status = "fail" if differences else "pass"
    return Result(status, f"{boards} of {recorded} boards judged, {differences} differ", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
