"""One command for a slot's bought bonuses (BCMD): every bonus of the plan is bought in its own checked run.

    py -3.14 -I TOOLS/run_bonuses.py <slot> [--only standard,luxury] [--drop-after-spin MS] [--day YYYY-MM-DD]
        [--pause 20] [--evidence <dir>] [--viewport 1920x1080]

The plan (the STORE button and one price button per bonus, with the server mode where it is known) is
TOOLS/ws_capture/bonuses.public.json. Each run is run_live with one purchase and no other bet, buttons pressed by
their whole names, a video beside the evidence, the report and the secret scan; runs are 120 s apart (`--pause`) and
the first failure stops the series. --drop-after-spin cuts the connection after the purchase (the
reconnect test). Exit codes: 0 every bonus bought and checked, 1 a run failed, 2 usage, 3 a secret, 4 report failed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.frames import ContractError, read_frames  # noqa: E402
from common.pacing import PAUSE_S  # noqa: E402
from frame_decoder.decoder import decode_all, pair_acks  # noqa: E402
from run_live import run_live, utf8_output  # noqa: E402
from slot_inventory.inventory import EVIDENCE_ROOT, SLOTS_PATH, CaptureRun, Slot, live_capture, load_slots  # noqa: E402

TOOLS = Path(__file__).resolve().parent
PLANS_PATH = TOOLS / "ws_capture" / "bonuses.public.json"
VIDEOS_ROOT = TOOLS.parent / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "videos"


def load_plans(path: Path = PLANS_PATH) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8"))["slots"]


def planned_buy(buy: str | dict) -> tuple[str, str | None]:
    """A buy is its price button, or {"price": button, "mode": the mode the server has to answer}."""
    return (buy, None) if isinstance(buy, str) else (buy["price"], buy.get("mode"))


def purchase(frames_path: Path, price: str, planned_mode: str | None = None) -> tuple[bool, str] | None:
    """(bought, what) from the recorded spin answer: a bonus at the planned price. None: no bet reached the server."""
    try:
        spins = [e for e in pair_acks(decode_all(read_frames(frames_path))) if e.request.event == "spin"]
    except (ContractError, ValueError) as error:
        return False, f"the recorded frames cannot be read ({error})"
    if not spins:
        return None
    if len(spins) > 1:
        return False, "the recording holds two bets or more: two spin requests reached the server"
    answer = spins[0].ack.data if spins[0].ack is not None else None
    if answer is None:
        return False, "the bet was sent and its answer never recorded: the purchase is not confirmed"
    data = answer[0].get("data") if isinstance(answer, list) and answer and isinstance(answer[0], dict) else None
    if not isinstance(data, dict):
        return False, "the server did not accept the purchase"
    mode, stake = data.get("mode"), data.get("stake")
    planned = Decimal(price.split()[0].replace(",", ""))
    if mode in (None, "base"):
        return False, f"mode={mode} is not a bought bonus"
    if planned_mode and mode != planned_mode:
        return False, f"mode={mode}, the plan says {planned_mode}"
    if stake is None or Decimal(str(stake)) != planned:
        return False, f"stake {stake}, the plan says {planned}"
    return True, f"mode={mode} stake={stake} win={data.get('win')}"


def _round_was_over(folder: Path) -> bool:
    """What capture wrote at the cut: a round already finished restores nothing."""
    noted = folder / "reconnect.json"
    return noted.is_file() and json.loads(noted.read_text(encoding="utf-8")).get("roundOpenAtCut") is False


def run_bonuses(
    slot: Slot,
    plan: dict,
    day: str,
    evidence_root: Path,
    videos_root: Path,
    only: list[str] | None = None,
    drop_after_spin: int | None = None,
    capture: Callable[..., CaptureRun] = live_capture,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = lambda line: print(line, flush=True),
    pause: int = PAUSE_S,
    viewport: str | None = None,
) -> int:
    unknown = [name for name in only or [] if name not in plan["buys"]]
    if unknown:
        log(f"no such bonus: {', '.join(unknown)}; the plan of {slot.slug} has {', '.join(plan['buys'])}")
        return 2
    names = [name for name in plan["buys"] if not only or name in only]
    kind = "reconnect" if drop_after_spin is not None else "buy"
    summary: list[str] = []
    code = 0
    for name in names:
        if code:
            summary.append(f"{name}: not run")
            continue
        price, planned_mode = planned_buy(plan["buys"][name])
        extra = ("--press", f"{plan['open']}|{price}", "--exact-press")
        if viewport:
            extra += ("--viewport", viewport)
        if drop_after_spin is not None:
            extra += ("--drop-after-spin", str(drop_after_spin))
        if plan.get("manualSpins"):
            extra += ("--manual-spins",)
        log(f"=== {slot.slug}: {kind} {name} ({price})")
        folders: list[Path] = []

        def noting(run_slot: Slot, out_dir: Path, spins: int, extra: tuple[str, ...] = ()) -> CaptureRun:
            folders.append(out_dir)
            # The video folder carries the name of its evidence folder, so each run has its own and they match.
            video = ("--video", str(Path(videos_root) / f"{run_slot.slug}_{out_dir.name}"))
            return capture(run_slot, out_dir, spins, extra=extra[:2] + video + extra[2:])

        code = run_live(slot, 0, day, evidence_root, capture=noting, sleep=sleep, log=log, extra=extra,
                        label=f"{kind}_{name}", pause=pause)
        frames = folders[0] / "frames.jsonl" if folders else None
        result = purchase(frames, price, planned_mode) if frames is not None and frames.is_file() else None
        folder = folders[0].name if folders else "no folder"
        if code:
            summary.append(f"{name}: FAILED (exit {code}, {folder})")
        elif result is None:
            code = 1
            summary.append(f"{name}: FAILED, nothing was bought ({folder})")
        elif not result[0]:
            code = 1
            summary.append(f"{name}: FAILED, {result[1]} ({folder})")
        elif drop_after_spin is not None and _round_was_over(folders[0]):
            code = 1
            summary.append(f"{name}: NOT TESTED, the round had ended before the cut ({folder})")
        else:
            summary.append(f"{name}: bought {result[1]} ({folder})")
    for line in summary:
        log(line)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("slot")
    parser.add_argument("--only", help="bonus names of the plan, split by ,")
    parser.add_argument("--drop-after-spin", type=int, help="ms after the purchase to cut the connection")
    parser.add_argument("--day", default=date.today().isoformat())
    parser.add_argument("--pause", type=int, default=PAUSE_S, help="seconds between two purchases")
    parser.add_argument("--evidence", type=Path, help="folder of the recordings; videos go to <dir>/videos")
    parser.add_argument("--viewport", default="1920x1080", help="WIDTHxHEIGHT of the run without a window")
    args = parser.parse_args(argv)
    slot = next((s for s in load_slots(SLOTS_PATH) if s.slug == args.slot), None)
    plan = load_plans().get(args.slot)
    if slot is None or plan is None:
        print(f"no bonus plan for {args.slot!r}: add it to {PLANS_PATH.name}", file=sys.stderr)
        return 2
    only = None if args.only is None else [name for name in args.only.split(",") if name]
    if only == []:
        print("--only names no bonus", file=sys.stderr)
        return 2
    size = plan.get("viewport")
    if plan["open"].startswith("@") and args.viewport != size:
        # A point on the canvas holds only on the screen it was read on: elsewhere it is another button.
        print(f"{plan['open']} was read at {size}, not at {args.viewport}", file=sys.stderr)
        return 2
    videos = args.evidence / "videos" if args.evidence else VIDEOS_ROOT
    return run_bonuses(slot, plan, args.day, args.evidence or EVIDENCE_ROOT, videos, only, args.drop_after_spin,
                       pause=args.pause, viewport=args.viewport)


if __name__ == "__main__":
    utf8_output()
    sys.exit(main())
