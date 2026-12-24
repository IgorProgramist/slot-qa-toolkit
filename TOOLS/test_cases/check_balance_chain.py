"""The balance moves in two steps with nothing lost or added twice (RJ-5 over every recorded round).

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import TOOLS  # noqa: E402,F401
from common.frames import ContractError  # noqa: E402
from common.verdicts import Verdict  # noqa: E402
from frame_decoder.decoder import DecodeError  # noqa: E402
from run_slice import analyse  # noqa: E402
from kit import Result, Slot, run_one  # noqa: E402

BUG = "generic"


def check(slot: Slot) -> Result:
    rounds, unread, wrong, decided, rows = 0, 0, [], 0, 0
    for frames in slot.frames:
        try:
            findings, _, count = analyse(frames)
        except (ContractError, DecodeError, ValueError):  # no initial_state, cut frames
            unread += 1
            continue
        rounds += count
        chain = [f for f in findings if f.id.startswith("RJ-5")]
        rows += len(chain)
        decided += sum(f.verdict is not Verdict.NOT_OBSERVED for f in chain)
        wrong += [f"{frames.parent.name}: {f.id}" for f in chain if f.verdict is Verdict.MISMATCH]
    if not rounds or not decided:
        return Result("not_run", f"no balance row could be decided over {rounds} rounds")
    if wrong:
        return Result("fail", f"{len(wrong)} of {decided} balance rows: {'; '.join(wrong[:3])}", slot.evidence)
    fact = f"{decided} of {rows} balance rows decided over {rounds} rounds, {unread} recording(s) unread"
    return Result("pass", fact, slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
