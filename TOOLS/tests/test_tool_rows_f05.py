"""TODO rows COS1 and TOOLFIX: the per-run report reads like text, and an HTTP stop keeps its own exit code."""

import shutil
from pathlib import Path

from common.config import FIXTURE_PATH
from common.verdicts import Finding, Verdict
from report_build.minimal import build_report
from run_live import run_live
from run_slice import run_slice
from slot_inventory.inventory import CaptureRun, Slot


def test_a_dict_in_a_cell_is_written_as_pairs(tmp_path: Path):
    finding = Finding("RJ-1", Verdict.MATCH, "one ulid", {"request": "A1", "ack": "A1"}, "frames", "")

    text = build_report("slot_milk", [finding], [], tmp_path / "report.html").read_text(encoding="utf-8")

    assert "request=A1, ack=A1" in text
    assert "{" not in text.split("<table>")[1].split("</table>")[0]


def test_the_report_lists_refused_requests_as_observations(tmp_path: Path):
    shutil.copy(FIXTURE_PATH, tmp_path / "frames.jsonl")
    (tmp_path / "http_errors.txt").write_text("403 https://cdn.example/a.png\n", encoding="utf-8")

    text = run_slice(tmp_path / "frames.jsonl", "slot_milk", tmp_path).read_text(encoding="utf-8")

    assert "Відмовлені запити" in text and "403 https://cdn.example/a.png" in text


def test_a_run_without_refused_requests_has_no_such_section(tmp_path: Path):
    shutil.copy(FIXTURE_PATH, tmp_path / "frames.jsonl")

    text = run_slice(tmp_path / "frames.jsonl", "slot_milk", tmp_path).read_text(encoding="utf-8")

    assert "Відмовлені запити" not in text


def test_an_http_stop_keeps_exit_code_5(tmp_path: Path):
    def stopped(slot: Slot, out_dir: Path, spins: int) -> CaptureRun:
        out_dir.mkdir(parents=True)
        (out_dir / "diagnostics.txt").write_text("stop\n", encoding="utf-8")
        return CaptureRun(5, None, "HTTP_STOP: 429")

    lines: list[str] = []
    slot = Slot("slot_milk", "https://atata.games/games/slot_milk/play")  # guard-allow

    code = run_live(slot, 3, "2026-12-23", tmp_path, capture=stopped, sleep=lambda _: None, log=lines.append)

    assert code == 5


def test_a_purchase_that_bought_nothing_is_not_done(tmp_path: Path):
    def nothing(slot: Slot, out_dir: Path, spins: int, extra: tuple[str, ...]) -> CaptureRun:
        out_dir.mkdir(parents=True)
        kept = []
        for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines():
            if '[\\"spin\\",' in line:  # everything up to the first bet: the config is there, no round is
                break
            kept.append(line)
        (out_dir / "frames.jsonl").write_text("\n".join(kept) + "\n", encoding="utf-8")
        return CaptureRun(0, 5, "")

    lines: list[str] = []
    slot = Slot("slot_milk", "https://atata.games/games/slot_milk/play")  # guard-allow

    code = run_live(slot, 0, "2026-12-23", tmp_path, capture=nothing, sleep=lambda _: None, log=lines.append,
                    extra=("--press", "Buy", "--exact-press"), require_bet=True)

    assert code == 4 and any("nothing was bought" in line for line in lines)
