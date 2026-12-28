"""One command for a new slot: the queue of every live pass for it (F03 tool 6).

    py -3.14 -I tools/qa_tools/new_slot.py <slot> <folder>    # writes jobs_<slot>.jsonl and prints what to run

It starts nothing: the queue is run by night_queue, then run_all and page build the results. Purchases appear only for
a slot that already has a plan in ws_capture/bonuses.public.json.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS / "test_cases"))
sys.path.insert(0, str(TOOLS))

import live_plan  # noqa: E402
from kit import slots  # noqa: E402

# The same stop words as tools/README.md: the recorder prints HTTP 429 or 403 only for a rate limit or a non-asset 403.
HALT = r"HTTP (429|403) |capture failed \(exit 5\)|DO NOT COMMIT|ERR_INTERNET_DISCONNECTED"


def plan(slug: str, root: Path, day: str) -> Path:
    which = [slot for slot in slots() if slot.name == slug]
    if not which:
        raise ValueError(f"{slug} is not listed: add its address to tools/ws_capture/slots.public.json first")
    plans = live_plan.load_plans()
    found = [job for phase in (1, 2, 3) for job in live_plan.jobs(which, plans, Path(root), phase, day)]
    out = Path(root) / f"jobs_{slug}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(job, ensure_ascii=False) + "\n" for job in found), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__)
        return 2
    out = plan(args[0], Path(args[1]).resolve(), date.today().isoformat())
    print(out)
    if not (out.parent.parent.name == "tools/testdata/testing" and out.parent.name.startswith("all_slots_")):
        print("warning: run_all and page read recordings only from tools/testdata/testing/all_slots_*: use such a folder", file=sys.stderr)
    print("run 1 from the package root, 2 and 3 from the worklog folder:")
    print(f"1. py -3.14 -X utf8 tools/run_queue/night_queue.py {out} {out.with_name('ledger.jsonl')} --logs {out.with_name('logs')}"
          f' --halt-on "{HALT}" --stop-file {out.with_name("stop")}\n'
          "2. py -3.14 -I tools/test_cases/run_all.py\n3. py -3.14 -I tools/test_cases/page.py")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
