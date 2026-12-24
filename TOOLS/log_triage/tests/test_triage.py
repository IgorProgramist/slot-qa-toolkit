"""F02 Task 10: console, HTTP and failure lines of every run, grouped by slot and cause."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from log_triage import triage  # noqa: E402


def _run(root: Path, slot: str, name: str, console: str = "(none)\n", errors: str | None = None) -> None:
    run = root / slot / name
    run.mkdir(parents=True)
    (run / "frames.jsonl").write_text("x", encoding="utf-8")
    (run / "console.txt").write_text(console, encoding="utf-8")
    if errors is not None:
        (run / "http_errors.txt").write_text(errors, encoding="utf-8")


def test_lines_are_grouped_by_slot_and_cause_across_runs(tmp_path) -> None:
    refused = "console: Failed to load resource: the server responded with a status of 403 ()\n"
    _run(tmp_path, "slot_a", "r1", refused * 2, "403 d1.cloudfront.net/assets/bonus-intro/a.avif\n403 d1.cloudfront.net/assets/bonus-intro/b.avif\n")
    _run(tmp_path, "slot_a", "r2", refused)
    _run(tmp_path, "slot_b", "r1", "console: WebSocket connection to 'wss://api.x.com/socket.io/?EIO=4' failed: Error: net::ERR_INTERNET_DISCONNECTED\n")

    rows = triage.triage([tmp_path], logs=[])

    table = {(row["slot"], row["cause"]): (row["lines"], row["runs"]) for row in rows}
    assert table[("slot_a", "console: Failed to load resource: the server responded with a status of 403 ()")] == (3, 2)
    assert table[("slot_a", "HTTP 403 assets/bonus-intro/*.avif")] == (2, 1)
    assert table[("slot_b", "console: WebSocket connection failed: net::ERR_INTERNET_DISCONNECTED")] == (1, 1)


def test_a_failed_run_of_the_queue_is_a_cause_with_its_code(tmp_path) -> None:
    log = tmp_path / "logs" / "store_slot_milk.log"
    log.parent.mkdir()
    log.write_text("step: x\ncapture failed (exit 7): PRESS_FAILED: could not press Buy bonus: locator.click: Timeout\n", encoding="utf-8")

    rows = triage.triage([], logs=[log.parent])

    assert rows == [{"slot": "slot_milk", "cause": "capture failed: PRESS_FAILED", "lines": 1, "runs": 1,
                     "example": "store_slot_milk"}]


def test_quiet_runs_leave_nothing(tmp_path) -> None:
    _run(tmp_path, "slot_a", "r1")
    assert triage.triage([tmp_path], logs=[]) == []
