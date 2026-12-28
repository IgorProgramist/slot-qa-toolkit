"""The queue of live runs of every slot for night_queue (F02 Task 4 and 5).

    py -3.14 -I tools/test_cases/live_plan.py --root <dir> --phase 1 --write     # jobs_phase1.jsonl in <dir>
    py -3.14 -I tools/test_cases/live_plan.py --root <dir> --phase 1 --check     # every button name was seen before
    py -3.14 -I tools/test_cases/live_plan.py --root <dir> --summary             # summary.csv from <dir>/ledger.jsonl

Phase 1: the window matrix, three spins, the rules passes and, for a slot with buys in its config, a look into the
store (no bet). Phase 2: one purchase per job of ws_capture/bonuses.public.json. Phase 3: one spin in Firefox and Edge
(WebKit on Windows has no Web Audio). Phase 4: three spins per slot
on a real Android phone over adb. Play money only; one run at a time,
5 s apart (D-084); a 429 or a non-asset 403 stops the queue (--halt-on).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE, TOOLS, Slot, slots  # noqa: E402
from run_bonuses import load_plans  # noqa: E402
from common.pacing import PAUSE_S  # noqa: E402

VIEWPORT = "1920x1080"
ROOT = BASE / "tools/testdata/testing" / "all_slots_2026-12-23"
# Every slot with a buy gets a look into its store (no bet). How the store opens: a button name, or the point of a canvas button confirmed at 1920x1080 (retest 12-23).
STORE = {"slot_milk": "@956,882", "slot_santas_jugs": "Buy Bonus", "slot_sekhmets_jugs": "Buy Bonus",
         "slot_christmas_coin": "@740,895", "slot_glifo": "@109,553", "slot_glifo_lighthouse": "@109,553"}
RULES = {"rules": ("en", "Menu|Paytable"), "howto_es": ("es", "Menú|¿Cómo jugar?"), "paytable_es": ("es", "Menú|Tabla de pagos")}
# The slots whose Spanish file lacks keys of the paytable screens (check_lang_keys).
ES_PAYTABLE = ("slot_santas_jugs", "slot_sekhmets_jugs")
# Windows of a slot the capture does not press itself: pressed before the rules buttons.
FIRST_PRESS = {("slot_glifo", "es"): "JUGAR", ("slot_glifo_lighthouse", "es"): "JUGAR"}
# Rules buttons of a slot whose menu differs: Joker 777 has no Paytable (queue of 12-23).
OWN_PRESS = {("slot_joker_777", "rules"): "Menu|How to play?"}
BROWSERS = ("firefox", "msedge")


def _live(name: str, spins: int, label: str, root: Path, day: str, extra: list[str]) -> dict:
    argv = ["py", "-3.14", "-I", "-X", "utf8", str(TOOLS / "run_live.py"), name, "--spins", str(spins), *extra,
            "--day", day, "--label", label, "--viewport", VIEWPORT, "--evidence", str(root), "--pause", str(PAUSE_S)]
    return _job(f"{label}_{name}", argv, 1200 + 60 * spins)


def _job(job_id: str, argv: list[str], timeout_s: int) -> dict:
    # A capture writes a "waiting" line every 15 s; the window matrix is silent about 3 min at most. 300 s is a hung run.
    return {"id": job_id, "argv": argv, "retries": 0, "once": True, "timeout_s": timeout_s, "stall_s": 300, "pause_s": PAUSE_S}


def jobs(which: list[Slot], plans: dict, root: Path, phase: int, day: str) -> list[dict]:
    if phase == 2:
        found = []
        for slot in which:
            for name in plans.get(slot.name, {}).get("buys", {}):
                argv = ["py", "-3.14", "-I", "-X", "utf8", str(TOOLS / "run_bonuses.py"), slot.name, "--only", name,
                        "--day", day, "--viewport", VIEWPORT, "--evidence", str(root), "--pause", str(PAUSE_S)]
                found.append(_job(f"buy_{slot.name}_{name}", argv, 2100))
        return found
    if phase == 4:  # a real phone over adb: its own screen, three spins per slot
        return [_job(f"android_{slot.name}", ["py", "-3.14", "-I", "-X", "utf8", str(TOOLS / "run_live.py"), slot.name,
                                            "--spins", "3", "--android", "--keep-screenshots", "--day", day, "--evidence",
                                            str(root), "--pause", str(PAUSE_S)], 1400) for slot in which]
    if phase == 3:
        return [_live(slot.name, 1, browser, root, day, ["--browser", browser]) for slot in which for browser in BROWSERS]
    found = []
    for slot in which:
        url = f"https://atata.games/games/{slot.name}/play"
        matrix = ["node", str(TOOLS / "ws_capture" / "window_matrix.mjs"), "--page-url", url, "--out",
                  str(root / slot.name / "matrix")]
        found.append(_job(f"matrix_{slot.name}", matrix, 600))
        found.append(_live(slot.name, 3, "spins", root, day, ["--keep-screenshots"]))
        buys = slot.config.buy if slot.config else {}
        if buys:
            found.append(_live(slot.name, 0, "store", root, day, ["--press", STORE.get(slot.name, "Bonus Buy"),
                                                                 "--keep-screenshots"]))
        for label, (lang, press) in RULES.items():
            if label == "paytable_es" and slot.name not in ES_PAYTABLE:
                continue
            press = OWN_PRESS.get((slot.name, label), press)
            if first := FIRST_PRESS.get((slot.name, lang)):
                press = f"{first}|{press}"
            found.append(_live(slot.name, 0, label, root, day, ["--lang", lang, "--press", press, "--keep-screenshots"]))
    return found


def _seen(slot: Slot) -> set[str]:
    names = set()
    for run in slot.runs:
        aria = run / "aria_snapshot.txt"
        if aria.exists():
            names |= set(re.findall(r'button "([^"]+)"', aria.read_text(encoding="utf-8")))
    return names


def check(found: list[dict], which: list[Slot]) -> tuple[list[str], list[str]]:
    """(buttons nobody has seen, buttons seen only on another slot) as "job: name"."""
    seen = {slot.name: _seen(slot) for slot in which}
    anywhere = set().union(*seen.values()) if seen else set()
    missing, assumed = [], []
    for job in found:
        argv = job["argv"]
        if "--press" not in argv:
            continue
        name = next(part for part in argv if part in seen)
        for button in argv[argv.index("--press") + 1].split("|"):
            if button.startswith(("@", "see:")):
                continue
            if button not in seen[name]:
                (assumed if button in anywhere else missing).append(f"{job['id']}: {button}")
    return missing, assumed


def write(found: list[dict], root: Path, phase: int) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    # The recordings stay out of git until they are scanned; the queue files are kept.
    (root / ".gitignore").write_text("*\n!.gitignore\n!jobs_*.jsonl\n!ledger.jsonl\n!summary.csv\n", encoding="utf-8")
    path = root / f"jobs_phase{phase}.jsonl"
    path.write_text("".join(json.dumps(job, ensure_ascii=False) + "\n" for job in found), encoding="utf-8")
    return path


def summary(ledger: Path, root: Path) -> Path:
    """One row per job of the ledger: how it ended and the last line its log printed."""
    status = {}
    for line in Path(ledger).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if not str(row.get("id", "")).startswith("_"):
            status[row["id"]] = row.get("status", "")
    out = Path(root) / "summary.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("slot", "job", "status", "last_line"))
        writer.writeheader()
        for job, state in status.items():
            log = Path(root) / "logs" / f"{job}.log"
            lines = log.read_text(encoding="utf-8", errors="replace").split("\n") if log.exists() else []
            last = next((line.strip() for line in reversed(lines) if line.strip()), "")
            slot = job[job.index("slot_"):] if "slot_" in job else ""
            if job.startswith("buy_"):
                slot = next((s.name for s in slots() if job.startswith(f"buy_{s.name}_")), slot)
            writer.writerow({"slot": slot, "job": job, "status": state, "last_line": last})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path)
    parser.add_argument("--phase", type=int, choices=(1, 2, 3, 4), default=1)
    parser.add_argument("--day", default=date.today().isoformat())
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.root is None:
        if args.write and (ROOT / "ledger.jsonl").exists():
            print(f"a queue has run in {ROOT}: its plan is not rewritten by default, give --root", file=sys.stderr)
            return 2
        args.root = ROOT
    if args.summary:
        print(summary(args.root / "ledger.jsonl", args.root))
        return 0
    which = slots()
    found = jobs(which, load_plans(), args.root.resolve(), args.phase, args.day)
    if args.check:
        missing, assumed = check(found, which)
        for line in assumed:
            print(f"seen on another slot only: {line}")
        for line in missing:
            print(f"NEVER SEEN: {line}")
        print(f"{len(found)} jobs, {len(missing)} button(s) never seen, {len(assumed)} seen elsewhere")
        return 1 if missing else 0
    print(write(found, args.root, args.phase), f"{len(found)} jobs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
