"""The round rules of every recording in one row: price of the mode, free spins, win cap, unknown fields, numbers
stated twice and the provably-fair data (RJ-3b, RJ-6, RJ-8, RJ-9, SRC, FAIR).

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, run_one  # noqa: E402
from common.config import ConfigError  # noqa: E402
from common.frames import ContractError  # noqa: E402
from common.verdicts import Verdict  # noqa: E402
from frame_decoder.decoder import DecodeError  # noqa: E402
from run_slice import analyse  # noqa: E402

BUG = "generic"

PREFIXES = ("RJ-3b", "RJ-6", "RJ-8", "RJ-9", "SRC", "FAIR")


def check(slot: Slot) -> Result:
    rounds = decided = total = 0
    wrong, first = [], None
    for frames in slot.frames:
        try:
            findings, _, count = analyse(frames)
        except ConfigError:
            raise
        except (ContractError, DecodeError, ValueError):  # no initial_state, cut frames
            continue
        rounds += count
        for finding in findings:
            if not finding.id.startswith(PREFIXES):
                continue
            # The cap rule says something only when a round reached the cap.
            below = str(finding.expected).startswith("maxWinReached False")
            if finding.id.startswith("RJ-8") and finding.verdict is Verdict.MATCH and below:
                continue
            total += 1
            decided += finding.verdict is not Verdict.NOT_OBSERVED
            if finding.verdict is Verdict.MISMATCH:
                first = first or frames.parent
                wrong.append(f"{frames.parent.name}: {finding.id}")
    if not rounds or not decided:
        return Result("not_run", f"no recorded round a rule could decide (0 of {total} rows)")
    if wrong:
        return Result("fail", f"{len(wrong)} of {decided} decided rows: {'; '.join(wrong[:3])}", slot.relative(first))
    return Result("pass", f"{decided} of {total} rule rows decided over {rounds} rounds, none wrong", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
