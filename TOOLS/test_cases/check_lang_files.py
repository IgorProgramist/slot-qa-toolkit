"""Every language the start window offers has its translation file.

    py -3.14 -I TOOLS/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import OFFERED  # noqa: E402
from kit import Result, Slot, run_one  # noqa: E402

BUG = "BUG-05"


def check(slot: Slot) -> Result:
    if not slot.langs:
        return Result("not_run", "no language file was fetched for this slot")
    missing = [code for code in OFFERED if not slot.langs.get(code)]
    if missing:
        have = f"{len(OFFERED) - len(missing)} of {len(OFFERED)} have one"
        return Result("fail", f"offered without a file: {', '.join(missing)} ({have})", slot.lang_root)
    return Result("pass", f"all {len(OFFERED)} offered languages have a file", slot.lang_root)


if __name__ == "__main__":
    sys.exit(run_one(check))
