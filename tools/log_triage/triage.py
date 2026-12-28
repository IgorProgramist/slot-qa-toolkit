"""Every console, HTTP and failure line of every run, grouped by slot and cause into one table.

    py -3.14 -I tools/log_triage/triage.py        # tools/testdata/testing/log_triage.csv

Read: console.txt and http_errors.txt of each recording and the logs of the queues. A file name in a refused asset is
replaced by its folder and extension, so forty files of one missing folder are one cause.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
EVIDENCE = BASE / "tools/testdata/deployment" / "report" / "evidence"
OUT = BASE / "tools/testdata/testing" / "log_triage.csv"
FIELDS = ("slot", "cause", "lines", "runs", "example")
SLOT = re.compile(r"slot_[a-z0-9_]+?(?=_[0-9]|$)|slot_[a-z0-9_]+")
NOT_SERVED = re.compile(r"^(\d{3}) [^/]+/(.*)$")


def cause_of(line: str) -> str:
    """One name per kind of line: addresses, identifiers and file names taken out."""
    if found := NOT_SERVED.match(line):
        folder, _, name = found[2].rpartition("/")
        return f"HTTP {found[1]} {folder + '/' if folder else ''}*.{name.rsplit('.', 1)[-1]}"
    line = re.sub(r"WebSocket connection to '[^']*' failed:.*?(net::\w+)?$", lambda m: f"WebSocket connection failed: {m[1] or 'error'}", line)
    return re.sub(r"https?://\S+|wss://\S+", "<url>", line)


def _job_slot(job: str) -> str:
    found = re.search(r"slot_[a-z0-9_]+", job)
    if not found:
        return ""
    name = found[0]
    slots = sorted((p.name for p in EVIDENCE.iterdir() if p.is_dir()), key=len, reverse=True) if EVIDENCE.is_dir() else []
    return next((slot for slot in slots if name == slot or name.startswith(slot + "_")), name)


def triage(roots: list[Path], logs: list[Path]) -> list[dict]:
    """`roots` hold <slot>/<run>/ recordings, `logs` the queue log folders."""
    found: dict[tuple[str, str], dict] = {}

    def add(slot: str, cause: str, run: str) -> None:
        row = found.setdefault((slot, cause), {"lines": 0, "runs": set()})
        row["lines"] += 1
        row["runs"].add(run)

    for root in roots:
        for run in sorted(Path(root).glob("*/*")):
            if not (run / "frames.jsonl").exists():
                continue
            for name in ("console.txt", "http_errors.txt"):
                path = run / name
                if not path.exists():
                    continue
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.strip() and line.strip() != "(none)":
                        add(run.parent.name, cause_of(line.strip()), run.name)
    for folder in logs:
        for path in sorted(Path(folder).glob("*.log")):
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if failed := re.match(r"capture failed \(exit \d+\): (\w+)", line):
                    add(_job_slot(path.stem), f"capture failed: {failed[1]}", path.stem)
    return [{"slot": slot, "cause": cause, "lines": row["lines"], "runs": len(row["runs"]), "example": sorted(row["runs"])[0]}
            for (slot, cause), row in sorted(found.items())]


def main() -> int:
    roots = [EVIDENCE, *sorted(BASE.glob("tools/testdata/testing/all_slots_*")), *sorted(BASE.glob("tools/testdata/testing/retest_*/runs"))]
    logs = [*BASE.glob("tools/testdata/testing/all_slots_*/logs"), *BASE.glob("tools/testdata/testing/retest_*/logs")]
    rows = triage(roots, logs)
    with OUT.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    causes = {}
    for row in rows:
        causes.setdefault(row["cause"], set()).add(row["slot"])
    for cause, slots in sorted(causes.items(), key=lambda item: -len(item[1])):
        print(f"{len(slots):2} slot(s)  {cause}")
    print(OUT, f"{len(rows)} rows")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
