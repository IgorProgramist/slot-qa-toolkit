"""Every check over every slot: one table, slot x check.

    py -3.14 -I tools/test_cases/run_all.py [--out <results.csv>]
"""

import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_balance_chain  # noqa: E402
import check_balance_display  # noqa: E402
import check_bet_limits  # noqa: E402
import check_bonus_pair  # noqa: E402
import check_chance_numbers  # noqa: E402
import check_files_missing  # noqa: E402
import check_gamble_offer  # noqa: E402
import check_gamble_text  # noqa: E402
import check_grammar_known  # noqa: E402
import check_holdwin  # noqa: E402
import check_lang_files  # noqa: E402
import check_lang_keys  # noqa: E402
import check_lang_numbers  # noqa: E402
import check_missed_wins  # noqa: E402
import check_paytable_text  # noqa: E402
import check_round_rules  # noqa: E402
import check_rtp  # noqa: E402
import check_wild_multiplier  # noqa: E402
from kit import BASE, Slot, safe, slots  # noqa: E402

CHECKS = [
    check_balance_chain, check_balance_display, check_bet_limits, check_bonus_pair, check_chance_numbers,
    check_files_missing, check_gamble_offer, check_gamble_text, check_grammar_known, check_holdwin, check_lang_files,
    check_lang_keys, check_lang_numbers, check_missed_wins, check_paytable_text, check_round_rules, check_rtp,
    check_wild_multiplier,
]


def _commit() -> str:
    try:
        done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=BASE, capture_output=True, text=True)
    except OSError:
        return "unknown"
    return done.stdout.strip() or "unknown"


def run(which: list[Slot], out: Path) -> Path:
    """The table of results and beside it results_meta.json: when, from which commit and over how much."""
    rows = [("slot", "check", "bug", "status", "fact", "evidence")]
    counts = {check.__name__: Counter() for check in CHECKS}
    for check in CHECKS:
        for slot in which:
            result = safe(check.check, slot)
            counts[check.__name__][result.status] += 1
            rows.append((slot.name, check.__name__, result.bug or check.BUG, result.status, result.fact, result.evidence))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle, lineterminator="\n").writerows(rows)
    meta = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": _commit(),
            "recordings": sum(len(slot.frames) for slot in which), "checks": counts}
    (out.parent / "results_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=BASE / "tools/testdata/testing" / "test_cases" / "results.csv")
    out = run(slots(), parser.parse_args(argv).out)
    with out.open(encoding="utf-8-sig", newline="") as handle:
        failed = [row for row in csv.DictReader(handle) if row["status"] == "fail"]
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for row in failed:
        print(f"FAIL {row['check']:22} {row['slot']:24} {row['fact']}")
    print(out, f"{len(failed)} failing slot checks")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
