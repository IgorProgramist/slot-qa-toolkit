"""One click: a game (or all of them) is played for three spins and a folder with everything about it is left.

    py -3.14 -I -X utf8 tools/launch/run_game.py <slot|all> --out <folder>

<folder>/<slot>/<date>_<time>/ holds screenshots/, summary.html, report.html, frames.jsonl and run.log.
Exit 0 all matched, 1 a round did not match, 2 the run could not start, 3 a secret is in the folder, 5 the server
refused (429 or 403). `all` stops on 3 and 5.
"""

import argparse
import html
import os
import sys
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_live import run_live, utf8_output  # noqa: E402
from run_slice import analyse  # noqa: E402
from slot_inventory.inventory import SLOTS_PATH, Slot, live_capture, load_slots  # noqa: E402

SPINS = 3
EXTRA = ("--keep-screenshots", "--viewport", "1280x720")


def options(platform: str, env) -> tuple[str, ...]:
    """A Linux machine with a screen but no graphics card (the CI runner) plays in a real window: without one the game
    drawn in software never takes the Spin click."""
    return EXTRA[:1] if platform != "win32" and env.get("DISPLAY") else EXTRA


def _findings(folder: Path) -> tuple[Counter, list[str]]:
    """(how many of each verdict, the lines that did not match) of the recording in the folder."""
    try:
        findings, _, _ = analyse(folder / "frames.jsonl")
    except Exception as error:  # no recording: the log already says why
        return Counter(), [f"запис не прочитано: {type(error).__name__}"]
    return Counter(f.verdict.value for f in findings), [f"{f.id}: {f.note}" for f in findings if f.verdict.value == "mismatch"]


def _summary(folder: Path, slot: Slot, code: int) -> None:
    counts, bad = _findings(folder)
    unread = code == 0 and any(line.startswith("запис не прочитано") for line in bad)
    verdict = {0: "усе зійшлося", 1: "є розбіжності", 2: "прогін не відбувся", 3: "у теці секрет: не надсилати",
               5: "сервер відмовив (429 або 403)"}[code]
    if unread:
        verdict = "запис не прочитано, перевірки не було"
    shots = sorted((folder / "screenshots").glob("*.*"))
    rows = "".join(f"<li>{html.escape(line)}</li>" for line in bad) or "<li>нема</li>"
    pictures = "".join(f'<figure><img src="screenshots/{html.escape(p.name)}" alt="{html.escape(p.stem)}" style="max-width:100%">'
                       f"<figcaption>{html.escape(p.stem)}</figcaption></figure>" for p in shots)
    links = " · ".join(f'<a href="{name}">{name}</a>' for name in ("report.html", "frames.jsonl", "run.log") if (folder / name).exists())
    (folder / "summary.html").write_text(
        '<!DOCTYPE html>\n<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{slot.slug}</title><style>body{{font-family:sans-serif;max-width:900px;margin:0 auto;padding:16px}}figure{{margin:12px 0}}</style></head><body>"
        f"<h1>{slot.slug}: {verdict}</h1><p>Перевірки раундів: збігаються {counts['match']}, не збігаються {counts['mismatch']}, "
        f"не було чого перевірити {counts['not_observed']}.</p><h2>Що не зійшлося</h2><ul>{rows}</ul><p>{links}</p>"
        f"<h2>Знімки</h2>{pictures}</body></html>\n", encoding="utf-8")


def _one(slot: Slot, out: Path, capture: Callable, sleep: Callable[[float], None]) -> int:
    now = datetime.now()
    day, clock = now.date().isoformat(), now.strftime("%H%M")
    lines: list[str] = []
    seen: list[Path] = []

    def log(line: str) -> None:
        lines.append(line)
        print(line, flush=True)

    def recording(slot: Slot, folder: Path, spins: int = 0, extra: tuple[str, ...] = ()):
        seen.append(Path(folder))
        return capture(slot, folder, spins, extra=extra)

    result = run_live(slot, SPINS, day, out, capture=recording, sleep=sleep, log=log, extra=options(sys.platform, os.environ), label=clock)
    folder = seen[0]
    folder.mkdir(parents=True, exist_ok=True)
    code = {0: 0, 3: 3, 5: 5}.get(result, 2)
    if code == 0 and _findings(folder)[0]["mismatch"]:
        code = 1
    log(f"{slot.slug}: exit {code}")
    (folder / "run.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _summary(folder, slot, code)
    print(f"result: {folder / 'summary.html'}", flush=True)
    return code


def main(argv: list[str], capture: Callable = live_capture, sleep: Callable[[float], None] = time.sleep) -> int:
    parser = argparse.ArgumentParser(prog="run_game.py")
    parser.add_argument("slot", help="a slot id or all")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    slots = load_slots(SLOTS_PATH)
    chosen = slots if args.slot == "all" else [s for s in slots if s.slug == args.slot]
    if not chosen:
        print(f"unknown slot {args.slot!r}: {', '.join(s.slug for s in slots)} or all", file=sys.stderr)
        return 2
    codes = []
    for slot in chosen:
        codes.append(_one(slot, args.out, capture, sleep))
        if codes[-1] in (3, 5):
            return codes[-1]
    # the worst first: a run that did not happen must not hide behind a game that matched
    return next((code for code in (2, 1) if code in codes), 0)


if __name__ == "__main__":
    utf8_output()
    sys.exit(main(sys.argv[1:]))
