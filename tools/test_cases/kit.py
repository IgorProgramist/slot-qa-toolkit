"""What every check shares: the slots, their recordings and language files, the shape of a result."""

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS), str(TOOLS / "report_build")]

from common.config import ConfigError, GameConfig, parse_initial_state  # noqa: E402
from common.frames import ContractError, read_frames  # noqa: E402
from frame_decoder.decoder import DecodeError, Exchange, decode_all, pair_acks  # noqa: E402
from slot_inventory.inventory import read_initial_data  # noqa: E402

BASE = TOOLS.parent
OFFERED = ("en", "es", "pt", "hy", "ka", "he", "ru", "uk")  # the language window of the demo (12-22, 12-23)


@dataclass(frozen=True)
class Result:
    status: str  # pass | fail | not_applicable | not_run
    fact: str
    evidence: str = ""
    bug: str = ""  # only when the check names another bug for this slot than its BUG


@dataclass(frozen=True)
class Slot:
    name: str
    base: Path = BASE

    @cached_property
    def runs(self) -> list[Path]:
        """Every recording of the slot: the evidence, the queues of all slots and the retests, by folder name."""
        testing = self.base / "tools/testdata/testing"
        roots = [self._evidence_root, *testing.glob(f"all_slots_*/{self.name}"),
                 *testing.glob(f"retest_*/runs/{self.name}")]
        found = [run for root in roots for run in root.glob("*") if (run / "frames.jsonl").exists()]
        return sorted(found, key=lambda run: (_started(run / "frames.jsonl"), run.name, str(run)))

    @property
    def _evidence_root(self) -> Path:
        return self.base / "tools/testdata/deployment" / "report" / "evidence" / self.name

    @property
    def evidence(self) -> str:
        """What a pass cites: the slot's evidence folder, or the folder of its newest recording."""
        folder = self._evidence_root
        if not folder.is_dir() and self.runs:
            folder = self.runs[-1].parent
        return self.relative(folder)

    @cached_property
    def recorded(self) -> list[tuple[Path, list[Exchange]]]:
        """Every readable recording with its requests and answers paired."""
        found = []
        for frames in self.frames:
            try:
                found.append((frames, pair_acks(decode_all(read_frames(frames)))))
            except (ContractError, DecodeError, ValueError):
                continue
        return found

    @cached_property
    def frames(self) -> list[Path]:
        return [run / "frames.jsonl" for run in self.runs if (run / "frames.jsonl").stat().st_size]

    @cached_property
    def langs(self) -> dict[str, dict[str, str]]:
        root = self.base / "tools/testdata/testing" / "real_samples" / "lang" / self.name
        return {p.stem[5:]: json.loads(p.read_text(encoding="utf-8-sig")) for p in sorted(root.glob("lang_*.json"))}

    @cached_property
    def lang_root(self) -> str:
        return f"tools/testdata/testing/real_samples/lang/{self.name}"

    @cached_property
    def data(self) -> dict | None:
        return next((found for path in reversed(self.frames) if (found := read_initial_data(path))), None)

    @property
    def config(self) -> GameConfig | None:
        return parse_initial_state(self.data) if self.data else None

    def relative(self, path: Path) -> str:
        return path.relative_to(self.base).as_posix()


def _started(frames: Path) -> str:
    """Time of the first frame: a folder name says nothing about which recording of a day is the later one."""
    with frames.open(encoding="utf-8", errors="replace") as handle:
        try:
            return str(json.loads(handle.readline()).get("ts") or "")
        except (ValueError, AttributeError):
            return ""


def slots(base: Path = BASE) -> list[Slot]:
    listed = json.loads((TOOLS / "ws_capture" / "slots.public.json").read_text(encoding="utf-8"))["slots"]
    return [Slot(entry["slug"], base) for entry in listed]


def answer(exchange: Exchange) -> dict | None:
    """`data` of the server's answer, or None when there is none."""
    body = exchange.ack.data if exchange.ack is not None else None
    data = body[0].get("data") if isinstance(body, list) and body and isinstance(body[0], dict) else None
    return data if isinstance(data, dict) else None


def spin_answers(exchanges: list[Exchange]) -> list[dict]:
    return [data for e in exchanges if e.request.event == "spin" and (data := answer(e)) is not None]


def steps_of(data: dict) -> list[dict]:
    return [step for step in (data.get("round") or {}).get("state") or [] if isinstance(step, dict)]


def config_of(exchanges: list[Exchange]) -> GameConfig | None:
    """The config this recording was made under (its own initial_state), not the newest one of the slot."""
    for exchange in exchanges:
        if exchange.request.event == "initial_state" and (data := answer(exchange)) is not None:
            return parse_initial_state(data)
    return None


def safe(check: Callable[[Slot], Result], slot: Slot) -> Result:
    """One unreadable file or config must not erase the table: the row says why it was not run."""
    try:
        return check(slot)
    except ConfigError as error:
        return Result("not_run", f"ConfigError: {error}")
    except Exception as error:
        return Result("not_run", f"the check crashed: {type(error).__name__}: {error}")


def run_one(check: Callable[[Slot], Result]) -> int:
    """The command line of a check: every slot, one line each. Exit 1 when a slot fails."""
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    failed = False
    for slot in slots():
        result = safe(check, slot)
        failed |= result.status == "fail"
        print(f"{slot.name:24} {result.status:15} {result.fact}")
    return 1 if failed else 0
