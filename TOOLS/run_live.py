"""One command from a slot to a checked report (LIVE1): pause -> live capture -> report -> secret scan.

    py -3.14 -I TOOLS/run_live.py <slot> [--spins 3] [--day YYYY-MM-DD] [--pause 20] [--evidence <dir>]

Exit codes: 0 report written and folder clean, 1 capture failed, 2 usage, 3 a secret is in the folder (do not commit),
4 the report could not be built,
5 the capture stopped on an HTTP 429/403 or the request budget. Live runs are at least 120 s apart (D-023), counted from the newest frames.jsonl of
the evidence folder; a queue gives its own pause (`--pause`, D-055) and folder (`--evidence`).
"""

import argparse
import re
import sys
import time
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.evidence_scan import EmptyEvidenceError, scan_folder  # noqa: E402
from common.pacing import PAUSE_S, seconds_to_wait  # noqa: E402
from run_slice import analyse, run_slice  # noqa: E402
from slot_inventory.inventory import (  # noqa: E402
    EVIDENCE_ROOT,
    SLOTS_PATH,
    CaptureRun,
    Slot,
    live_capture,
    load_slots,
    read_initial_data,
)


def unread_pictures(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg"))


def live_out_dir(evidence_root: Path, slug: str, day: str, label: str = "live") -> Path:
    """`<day>_live`, then `<day>_live2`, ...: an earlier run of the day is evidence and is not overwritten."""
    out, number = Path(evidence_root) / slug / f"{day}_{label}", 1
    while out.exists():
        number += 1
        between = "_" if label[-1:].isdigit() else ""  # spins30 + 2 must not read as 302 spins
        out = Path(evidence_root) / slug / f"{day}_{label}{between}{number}"
    return out


def run_live(
    slot: Slot,
    spins: int,
    day: str,
    evidence_root: Path,
    capture: Callable[[Slot, Path, int], CaptureRun] = live_capture,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = lambda line: print(line, flush=True),
    extra: tuple[str, ...] = (),
    label: str = "live",
    pause: int = PAUSE_S,
    require_bet: bool = False,  # a purchase run by hand or by a queue: no round means no bet
) -> int:
    wait = seconds_to_wait(evidence_root, time.time(), pause)
    if wait:
        log(f"waiting {wait} s: live runs are {pause} s apart")
        sleep(wait)
    out_dir = live_out_dir(evidence_root, slot.slug, day, label)
    run = capture(slot, out_dir, spins, **({"extra": extra} if extra else {}))
    code = 0
    partial = None
    if run.exit_code:
        log(f"capture failed (exit {run.exit_code}): {run.message}")
        code, partial = 5 if run.exit_code == 5 else 1, run.message or f"capture exit {run.exit_code}"  # 5: HTTP stop or budget
    else:
        log(f"captured {slot.slug}: requests={run.requests} folder={out_dir}")
    # A stopped run still holds its complete rounds: report them, marked partial (reviewer D5).
    if not partial or read_initial_data(out_dir / "frames.jsonl") is not None:
        try:
            log(f"report: {run_slice(out_dir / 'frames.jsonl', slot.slug, out_dir, partial=partial)}")
            # Said in the run's own output: a slot's mismatch must not hide among jobs that all read "done".
            findings, _, rounds = analyse(out_dir / "frames.jsonl")
            counts = Counter(finding.verdict.value for finding in findings)
            log("verdicts: " + " ".join(f"{name}={counts[name]}" for name in ("match", "mismatch", "not_observed")))
            if spins and rounds == 0 and any(finding.id.startswith("REFUSED") for finding in findings):
                log("no spin was answered with a round: nothing was checked")
                code = code or 4
            if require_bet and rounds == 0:
                log("nothing was bought: the purchase run holds no round")
                code = code or 4
        except Exception as error:  # a named failure; the folder is still scanned below
            log(f"report failed: {type(error).__name__}: {error}")
            code = code or 4
    try:
        hits = scan_folder(out_dir)
    except EmptyEvidenceError as error:
        log(f"secret scan: nothing to scan ({error})")
        return code or 1
    if hits:
        for hit in hits:
            log(f"  {hit.file}:{hit.line} {hit.kind}")
        log(f"secret scan: {len(hits)} hit(s) - DO NOT COMMIT {out_dir}")
        return 3
    log("secret scan: clean")
    pictures = unread_pictures(out_dir)
    if pictures:
        log(f"pictures are not scanned, look at them: {', '.join(pictures)}")
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("slot")
    parser.add_argument("--spins", type=int, help="default 3, or 0 with --press (the buy is the only bet)")
    parser.add_argument("--press", help="buttons to press in order, split by |; a canvas button as @x,y")
    parser.add_argument("--double", help="one button clicked twice after --press: the bets are counted (double.json)")
    parser.add_argument("--exact-press", action="store_true", help="whole button names only, and a longer wait (a purchase)")
    parser.add_argument("--drop-after-spin", help="ms after the bet to cut the connection")
    parser.add_argument("--video", help="folder for a video, outside the evidence folder")
    parser.add_argument("--browser", help="chromium (default), firefox, webkit or msedge")
    parser.add_argument("--device", help="a Playwright phone profile, e.g. \"iPhone 13\" or \"iPhone 13 landscape\"")
    parser.add_argument("--lang", help="game language code on the start window")
    parser.add_argument("--android", action="store_true", help="the Chrome of a real phone over adb")
    parser.add_argument("--second-window", action="store_true", help="open the session in a second window after the bets")
    parser.add_argument("--keep-screenshots", action="store_true")
    parser.add_argument("--manual-spins", action="store_true", help="press Spin for free spins that wait for the player")
    parser.add_argument("--viewport", help="WIDTHxHEIGHT without a window, e.g. 1920x1080 (for a queue of runs)")
    parser.add_argument("--label", help="what the run checked, for the name of its evidence folder")
    parser.add_argument("--day", default=date.today().isoformat())
    parser.add_argument("--pause", type=int, help=f"seconds after the newest recording of the folder (default {PAUSE_S})")
    parser.add_argument("--evidence", type=Path, help="folder of the recordings instead of the usual evidence folder")
    args = parser.parse_args(argv)
    slot = next((s for s in load_slots(SLOTS_PATH) if s.slug == args.slot), None)
    if slot is None:
        print(f"unknown slot {args.slot!r}: see {SLOTS_PATH.name}", file=sys.stderr)
        return 2
    if args.double and args.spins:
        print("--double cannot be combined with --spins: its two clicks are the only bets of the run", file=sys.stderr)
        return 2
    spins = args.spins if args.spins is not None else (0 if args.press or args.double else 3)
    options = (("--press", args.press), ("--double", args.double), ("--drop-after-spin", args.drop_after_spin), ("--video", args.video),
               ("--browser", args.browser), ("--device", args.device), ("--lang", args.lang), ("--viewport", args.viewport))
    extra = tuple(part for flag, value in options if value for part in (flag, value))
    extra += tuple(flag for flag, on in (("--second-window", args.second_window), ("--keep-screenshots", args.keep_screenshots),
                                     ("--manual-spins", args.manual_spins), ("--exact-press", args.exact_press),
                                     ("--android", args.android)) if on)
    # The evidence folder says what the run checked: <day>_webkit, <day>_iphone_13_lang_es, ...
    parts = [args.double and "double", args.android and "android", args.browser, args.device, args.lang and f"lang {args.lang}", args.second_window and "second window"]
    label = args.label or "_".join(re.sub(r"\W+", "_", part).strip("_").lower() for part in parts if part)
    options = {"extra": extra} if extra else {}
    if args.exact_press:  # --exact-press is how a purchase is run (run_bonuses has its own check)
        options["require_bet"] = True
    if args.pause is not None:
        options["pause"] = args.pause
    return run_live(slot, spins, args.day, args.evidence or EVIDENCE_ROOT, **options, **({"label": label} if label else {}))


def utf8_output() -> None:
    """A redirected run writes in the console code page: a character outside it must not end the run before the scan."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    utf8_output()
    sys.exit(main())
