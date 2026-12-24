"""LIVE1: one command from a slot to a checked report: pace, capture, report, secret scan."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from common.config import FIXTURE_PATH
from run_live import live_out_dir, main, run_live, seconds_to_wait
from slot_inventory.inventory import CaptureRun, Slot, capture_command

SLOT = Slot("slot_milk", "https://atata.games/games/slot_milk/play")  # guard-allow
HEX64 = "0123456789abcdef" * 4


class FakeCapture:
    def __init__(self, exit_code: int = 0, leak: str = "") -> None:
        self.exit_code, self.leak, self.calls = exit_code, leak, []

    def __call__(self, slot: Slot, out_dir: Path, spins: int) -> CaptureRun:
        self.calls.append((slot.slug, out_dir, spins))
        out_dir.mkdir(parents=True)
        if self.exit_code:
            (out_dir / "diagnostics.txt").write_text("pressed: []\n" + self.leak, encoding="utf-8")
            return CaptureRun(self.exit_code, None, "GATE_TIMEOUT: the game did not open")
        shutil.copy(FIXTURE_PATH, out_dir / "frames.jsonl")
        if self.leak:
            (out_dir / "aria_snapshot.txt").write_text(self.leak, encoding="utf-8")
        return CaptureRun(0, 77, "")


def _run(tmp_path: Path, fake: FakeCapture, pauses: list[float] | None = None, spins: int = 3):
    lines: list[str] = []
    code = run_live(
        SLOT, spins, "2026-12-22", tmp_path / "evidence", capture=fake, sleep=(pauses if pauses is not None else []).append,
        log=lines.append,
    )
    return code, "\n".join(lines)


def test_a_good_run_writes_the_report_and_scans_the_folder(tmp_path):
    fake = FakeCapture()

    code, output = _run(tmp_path, fake)

    out = tmp_path / "evidence" / "slot_milk" / "2026-12-22_live"
    assert code == 0
    assert fake.calls == [("slot_milk", out, 3)]
    assert (out / "report.html").exists()
    assert "requests=77" in output and "secret scan: clean" in output


def test_a_secret_in_the_folder_fails_the_run_and_names_the_line(tmp_path):
    code, output = _run(tmp_path, FakeCapture(leak="session=" + HEX64))

    assert code == 3
    assert "aria_snapshot.txt:1" in output and "DO NOT COMMIT" in output
    assert HEX64 not in output


def test_a_failed_capture_is_reported_and_its_diagnostics_are_still_scanned(tmp_path):
    code, output = _run(tmp_path, FakeCapture(exit_code=3, leak="session=" + HEX64))

    assert code == 3
    assert "GATE_TIMEOUT" in output and "diagnostics.txt:2" in output


def test_a_failed_capture_with_clean_diagnostics_exits_1(tmp_path):
    code, output = _run(tmp_path, FakeCapture(exit_code=3))

    assert code == 1
    assert "GATE_TIMEOUT" in output


def test_an_earlier_run_of_the_day_is_kept(tmp_path):
    _run(tmp_path, FakeCapture())
    second = FakeCapture()

    _run(tmp_path, second, pauses=[])

    assert second.calls[0][1].name == "2026-12-22_live2"
    assert live_out_dir(tmp_path / "evidence", "slot_milk", "2026-12-22").name == "2026-12-22_live3"


def test_the_pause_counts_from_the_newest_capture_of_any_slot(tmp_path):
    frames = tmp_path / "evidence" / "slot_a" / "d" / "frames.jsonl"
    frames.parent.mkdir(parents=True)
    frames.write_text("x", encoding="utf-8")
    written = frames.stat().st_mtime

    assert seconds_to_wait(tmp_path / "evidence", written + 30) == 90
    assert seconds_to_wait(tmp_path / "evidence", written + 500) == 0
    assert seconds_to_wait(tmp_path / "nothing", written) == 0


def test_the_run_sleeps_before_a_capture_that_follows_another(tmp_path):
    pauses: list[float] = []
    _run(tmp_path, FakeCapture(), pauses)
    _run(tmp_path, FakeCapture(), pauses)

    assert len(pauses) == 1 and 110 <= pauses[0] <= 120


def test_capture_command_takes_the_spin_count(tmp_path):
    command = capture_command(SLOT, tmp_path, spins=5)

    assert command[command.index("--spins") + 1] == "5"


def test_an_unknown_slot_is_refused_before_anything_runs(capsys):
    assert main(["slot_nope"]) == 2
    assert "slot_nope" in capsys.readouterr().err


def test_the_cli_runs_under_dash_i():
    script = Path(__file__).resolve().parents[1] / "run_live.py"

    done = subprocess.run([sys.executable, "-I", str(script), "slot_nope"], capture_output=True, text=True, encoding="utf-8")

    assert done.returncode == 2 and "slot_nope" in done.stderr


def test_a_failed_capture_with_complete_rounds_still_gets_a_report_marked_partial(tmp_path):
    """Reviewer D5: the rounds already captured are not thrown away."""

    class Partial(FakeCapture):
        def __call__(self, slot, out_dir, spins):
            out_dir.mkdir(parents=True)
            shutil.copy(FIXTURE_PATH, out_dir / "frames.jsonl")
            return CaptureRun(7, None, "NO_ROUND_FINISHED: no round_finished ACK")

    code, output = _run(tmp_path, Partial())

    report = (tmp_path / "evidence" / "slot_milk" / "2026-12-22_live" / "report.html").read_text(encoding="utf-8")
    assert code == 1
    assert "Прогін неповний" in report and "NO_ROUND_FINISHED" in report


def test_a_bonus_buy_goes_through_the_one_command_route(tmp_path):
    """Reviewer G3: --press, --drop-after-spin and --video reach the capture, and no spin is made besides the buy."""
    command = capture_command(SLOT, tmp_path, 0, ("--press", "10 USD", "--video", "v"))

    assert command[-4:] == ["--press", "10 USD", "--video", "v"] and command[command.index("--spins") + 1] == "0"


def test_the_command_line_of_run_live_passes_the_buy_options_on(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(spins=spins, **kwargs) or 0)

    assert main(["slot_milk", "--press", "@743,718|10 USD", "--drop-after-spin", "500", "--video", "videos/x"]) == 0

    assert seen == {"spins": 0, "extra": ("--press", "@743,718|10 USD", "--drop-after-spin", "500", "--video", "videos/x")}


def test_the_browser_phone_language_and_second_window_options_reach_the_capture(tmp_path, monkeypatch):
    """XBR1, phone, L1, REC2 all go through the one checked command."""
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(spins=spins, **kwargs) or 0)

    assert main(["slot_milk", "--spins", "1", "--browser", "webkit", "--device", "iPhone 13", "--lang", "es", "--second-window", "--keep-screenshots"]) == 0

    assert seen["spins"] == 1 and seen["extra"] == (
        "--browser", "webkit", "--device", "iPhone 13", "--lang", "es", "--second-window", "--keep-screenshots")


def test_the_evidence_folder_is_named_after_what_the_run_checked(monkeypatch):
    seen = []
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.append(kwargs.get("label", "live")) or 0)

    for options in (["--browser", "webkit"], ["--device", "iPhone 13 landscape"], ["--device", "iPhone 13", "--lang", "es"],
                    ["--second-window"], []):
        main(["slot_milk", *options])

    assert seen == ["webkit", "iphone_13_landscape", "iphone_13_lang_es", "second_window", "live"]


def test_a_viewport_and_a_label_reach_the_run(monkeypatch):
    """A queue run shows no window and its folder says what it checked."""
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(kwargs) or 0)

    assert main(["slot_milk", "--viewport", "1920x1080", "--label", "rules"]) == 0

    assert seen == {"extra": ("--viewport", "1920x1080"), "label": "rules"}


class RefusingCapture(FakeCapture):
    """The server answers every spin with an error: nothing was checked."""

    def __call__(self, slot: Slot, out_dir: Path, spins: int) -> CaptureRun:
        run = super().__call__(slot, out_dir, spins)
        frames = out_dir / "frames.jsonl"
        lines = []
        for line in frames.read_text(encoding="utf-8").splitlines():
            frame = json.loads(line)
            payload = frame["payload"]
            if payload.startswith("43") and '"event":"spin"' in payload:
                frame["payload"] = payload[: payload.index("[")] + json.dumps([{"event": "spin", "status": False}])
            lines.append(json.dumps(frame))
        frames.write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
        return run


def test_a_run_whose_spins_were_all_refused_is_not_a_success(tmp_path):
    code, output = _run(tmp_path, RefusingCapture())

    assert code == 4
    assert "no spin was answered" in output
