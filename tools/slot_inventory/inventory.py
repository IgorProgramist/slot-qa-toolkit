"""Slot inventory (T6b): one config-only capture per slot, then one CSV row per slot.

    py -3.14 -I tools/slot_inventory/inventory.py [--day YYYY-MM-DD] [--slots <file>]

Each capture is a live run of the public demo (gate mode, `--spins 0`). Live runs are 5 s apart (D-084), the first failed
capture stops the list, and a slot whose folder already holds an initial_state is read again without touching the site.
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.config import ConfigError, parse_initial_state  # noqa: E402
from common.frames import ContractError, read_frames  # noqa: E402
from common.pacing import PAUSE_S, seconds_to_wait  # noqa: E402
from common.redact import redact  # noqa: E402
from frame_decoder.decoder import DecodeError, decode_all, pair_acks  # noqa: E402

TOOLS = Path(__file__).resolve().parents[1]
BASE = TOOLS.parent
SLOTS_PATH = TOOLS / "ws_capture" / "slots.public.json"
EVIDENCE_ROOT = BASE / "tools/testdata/deployment" / "report" / "evidence"
CSV_PATH = BASE / "tools/testdata/testing" / "real_samples" / "slot_inventory.csv"
# Longer than every wait of the capture together (gate 90 s, a person at the first Spin 300 s, a bonus 600 s).
CAPTURE_TIMEOUT_S = 1200
# A purchase (marked by --exact-press) plays a bonus for minutes after the start windows.
PURCHASE_TIMEOUT_S = 1800
COLUMNS = (
    "slot", "title", "model", "version", "build", "rtp", "volatility", "grid", "lines_ways", "bonus_kinds",
    "buy_modes", "gamble", "extras", "parse", "requests", "http_403_until_config", "status",
)


class InventoryError(ValueError):
    """The slot list is not the list of public demo pages."""


@dataclass(frozen=True)
class Slot:
    slug: str
    url: str


@dataclass(frozen=True)
class CaptureRun:
    exit_code: int
    requests: int | None
    message: str


def load_slots(path: Path) -> list[Slot]:
    """Read the slot list; only the public page of each slug is accepted, so no session URL can get in."""
    entries = json.loads(Path(path).read_text(encoding="utf-8")).get("slots") or []
    if not entries:
        raise InventoryError(f"no slots in {Path(path).name}")
    slots = []
    for entry in entries:
        slug, url = str(entry.get("slug", "")), str(entry.get("url", ""))
        if not re.fullmatch(r"[a-z0-9_]+", slug):
            raise InventoryError(f"not a slot slug: {slug!r}")
        if url != f"https://atata.games/games/{slug}/play":
            raise InventoryError(f"the url of {slug} is not its public page")
        slots.append(Slot(slug, url))
    return slots


def capture_command(slot: Slot, out_dir: Path, spins: int = 0, extra: tuple[str, ...] = ()) -> list[str]:
    # A phone profile needs no window: a visible one drew the game in a narrow strip (live, 2026-12-22).
    # A given viewport needs none either: a queue of runs must not pop windows over the person at the computer.
    window = [] if {"--device", "--viewport", "--android"} & set(extra) else ["--headed"]
    return [
        "node", str(TOOLS / "ws_capture" / "capture.mjs"), "--out", str(out_dir), *window, "--wait-for-gate",
        "--page-url", slot.url, "--spins", str(spins), "--aria-snapshot", "--gate-timeout-s", "90", *extra,
    ]


def parse_capture_output(exit_code: int, stdout: str, stderr: str) -> CaptureRun:
    """The request count from the JSON line of a good run; the named error (redacted) of a failed one."""
    if exit_code != 0:
        try:
            return CaptureRun(exit_code, None, redact(json.loads(stdout.strip().splitlines()[-1])["error"]))
        except (IndexError, ValueError, KeyError, TypeError):
            pass  # no result line: the error is in stderr
    if exit_code == 0:
        try:
            result = json.loads(stdout.strip().splitlines()[-1])
            return CaptureRun(0, result.get("requests"), "")
        except (IndexError, ValueError, AttributeError):
            return CaptureRun(-1, None, "BadOutput: the capture printed no result line")
    errors = [line.strip() for line in stderr.splitlines() if line.strip()]
    named = [line for line in errors if re.match(r"(\w*Error|[A-Z][A-Z_]+):", line)]
    return CaptureRun(exit_code, None, redact((named or errors or ["no output"])[-1]))


_REAL_RUN = subprocess.run


def live_capture(slot: Slot, out_dir: Path, spins: int = 0, extra: tuple[str, ...] = ()) -> CaptureRun:
    # pytest sets this variable and child processes inherit it; a test that fakes subprocess.run starts nothing.
    if "PYTEST_CURRENT_TEST" in os.environ and subprocess.run is _REAL_RUN and any("atata.games" in str(part) for part in capture_command(slot, out_dir, spins, extra)):
        return CaptureRun(-1, None, "REFUSED: a test must not open the live demo: give it a fake capture")
    timeout = (PURCHASE_TIMEOUT_S if "--exact-press" in extra else CAPTURE_TIMEOUT_S) + 60 * spins
    try:
        done = subprocess.run(
            # stderr is not captured: the step and waiting lines of the capture are seen while it runs.
            capture_command(slot, out_dir, spins, extra), cwd=BASE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
            errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return CaptureRun(-1, None, f"TIMEOUT: the capture did not end in {timeout} s")
    except OSError as error:  # node is not there
        return CaptureRun(-1, None, redact(f"{type(error).__name__}: {error}"))
    return parse_capture_output(done.returncode, done.stdout, done.stderr or "")


def read_initial_data(frames_path: Path) -> dict | None:
    """`data` of the initial_state ACK of a capture, or None when the file does not hold one."""
    try:
        exchanges = pair_acks(decode_all(read_frames(Path(frames_path))))
    except (OSError, ContractError, DecodeError):
        return None
    for exchange in exchanges:
        if exchange.request.event == "initial_state" and exchange.ack is not None:
            body = exchange.ack.data
            if isinstance(body, list) and body and isinstance(body[0], dict) and isinstance(body[0].get("data"), dict):
                return body[0]["data"]
    return None


def other_build_pictures(pictures: list[Path]) -> list[str]:
    """Pictures whose recording is of another game build than the newest recording of that slot."""

    def game_of(run: Path) -> dict:
        data = read_initial_data(run / "frames.jsonl")
        return data.get("game", {}) if data else {}

    def started(run: Path) -> str:
        """The time of the first frame: folder names do not sort by time."""
        with (run / "frames.jsonl").open(encoding="utf-8") as handle:
            found = re.search(r'"ts":\s*"([^"]+)"', handle.readline())
        return found.group(1) if found else ""

    warnings = []
    for picture in pictures:
        run = next((p for p in picture.parents if (p / "frames.jsonl").exists()), None)
        if run is None or not (build := (game := game_of(run)).get("math", {}).get("build")):
            continue
        recorded = sorted((other for other in run.parent.iterdir() if (other / "frames.jsonl").exists()), key=started, reverse=True)
        # one folder may hold recordings of several games (a day of launch settings): only the same game is compared
        newest = next((found for other in recorded if (same := game_of(other)).get("game") == game.get("game")
                       and (found := same.get("math", {}).get("build"))), None)
        if build != newest:
            name = f"{run.parent.name}/{picture.relative_to(run.parent).as_posix()}"
            warnings.append(f"picture {name}: build {build}, the newest recording has build {newest}")
    return warnings


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _dicts(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def summarise(slug: str, data: dict) -> dict[str, str]:
    """One row of the inventory from the raw config, so a slot the parser cannot read still shows what it is."""
    game = _dict(data.get("game"))
    math, settings = _dict(game.get("math")), _dict(game.get("settings"))
    grid = _dict(settings.get("grid"))
    ways, lines = settings.get("ways"), settings.get("paylines")
    lines = lines if isinstance(lines, list) else None  # a slot the parser cannot read still gets its row
    try:
        parse_initial_state(data)
        parse = "ok"
    except (ConfigError, ArithmeticError, AttributeError, KeyError, TypeError, ValueError) as error:
        parse = f"{type(error).__name__}: {error}"
    holders = {**settings, "pots": data.get("pots")}
    antes = {str(a.get("mode")) for a in (settings.get("ante"), *_dicts(settings.get("antes"))) if isinstance(a, dict)}
    return {
        "slot": slug,
        "title": str(game.get("title") or ""),
        "model": str(math.get("model") or ""),
        "version": str(math.get("version") or ""),
        "build": str(math.get("build") or ""),
        "rtp": str(math.get("rtp", "")),
        "volatility": str(math.get("volatility") or ""),
        "grid": f"{grid.get('reels')}x{grid.get('rows')}" if grid else "not_observed",
        "lines_ways": f"{ways} ways" if ways else f"{len(lines)} lines" if lines else "not_observed",
        "bonus_kinds": "; ".join(str(b.get("kind", "?")) for b in _dicts(settings.get("bonusGames"))),
        "buy_modes": "; ".join(f"{m.get('name')} {m.get('cost')}" for m in _dicts(game.get("modes")) if m.get("name") not in {"base", *antes}),
        "gamble": "off" if game.get("gambleEnabled") is False else str(game.get("gambleMaxAttempts", "not_observed")),
        "extras": ", ".join(sorted(k for k in ("ante", "antes", "pots") if holders.get(k))),
        "parse": parse,
    }


def _http_403(out_dir: Path) -> int:
    path = out_dir / "http_errors.txt"
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, restval="")
        writer.writeheader()
        writer.writerows(rows)


def run_inventory(
    slots: list[Slot],
    evidence_root: Path,
    day: str,
    csv_path: Path,
    capture: Callable[[Slot, Path], CaptureRun] = live_capture,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = lambda line: print(line, flush=True),
    clock: Callable[[], float] = time.time,
) -> tuple[list[dict], int]:
    """Capture (or reuse) every slot in order; the CSV is rewritten after each row so a stop loses nothing."""
    rows: list[dict] = []
    live_runs = 0
    for number, slot in enumerate(slots, start=1):
        out_dir = Path(evidence_root) / slot.slug / f"{day}_inventory"
        record = out_dir / "run.json"
        data = read_initial_data(out_dir / "frames.jsonl")
        failure = None
        if data is None:
            wait = PAUSE_S if live_runs else seconds_to_wait(evidence_root, clock())  # another tool may have just run
            if wait:
                sleep(wait)
            live_runs += 1
            run = capture(slot, out_dir)
            data = read_initial_data(out_dir / "frames.jsonl") if run.exit_code == 0 else None
            if data is None:
                failure = f"failed (exit {run.exit_code}): {run.message or 'no initial_state ACK in frames.jsonl'}"
            else:
                record.write_text(json.dumps({"requests": run.requests}), encoding="utf-8")
        if failure:
            row = {"slot": slot.slug, "status": failure}
        else:
            requests = json.loads(record.read_text(encoding="utf-8")).get("requests") if record.exists() else None
            row = summarise(slot.slug, data)
            row |= {"requests": "" if requests is None else str(requests), "http_403_until_config": str(_http_403(out_dir)), "status": "ok"}
        rows.append(row)
        _write_csv(Path(csv_path), rows)
        details = ("lines_ways", "bonus_kinds", "buy_modes", "gamble", "parse", "requests", "http_403_until_config")
        log(f"[{number}/{len(slots)}] {slot.slug}: {row['status']}" + "".join(f" | {k}={row[k]}" for k in details if k in row))
        if failure:
            return rows, 1
    return rows, 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--slots", type=Path, default=SLOTS_PATH)
    parser.add_argument("--day", default=date.today().isoformat())
    args = parser.parse_args(argv)
    try:
        slots = load_slots(args.slots)
    except (OSError, ValueError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return run_inventory(slots, EVIDENCE_ROOT, args.day, CSV_PATH)[1]


if __name__ == "__main__":
    sys.exit(main())
