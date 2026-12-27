"""F02 Task 1: a queue of runs chooses its pause and its evidence folder; a purchase presses whole names only, waits
longer and, where the plan says so, has to buy the planned mode."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import run_bonuses as bonuses
import run_live as live
from common.pacing import PAUSE_S, seconds_to_wait
from slot_inventory import inventory
from tests.test_run_bonuses import PLAN, SLOT, FakeCapture


def test_a_given_pause_is_used(tmp_path):
    frames = tmp_path / "slot_a" / "run" / "frames.jsonl"
    frames.parent.mkdir(parents=True)
    frames.write_text("x", encoding="utf-8")
    written = frames.stat().st_mtime

    assert seconds_to_wait(tmp_path, written + 5, pause=20) == 15
    assert seconds_to_wait(tmp_path, written + 2) == PAUSE_S - 2 == 3
    assert seconds_to_wait(tmp_path, written + 4.6) == 1  # never earlier than the pause


def test_the_options_reach_the_run(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(root=root, **kwargs) or 0)

    assert live.main(["slot_milk", "--pause", "20", "--evidence", str(tmp_path)]) == 0

    assert seen == {"root": tmp_path, "pause": 20}


def _main_of_run_bonuses(monkeypatch, argv: list[str]) -> dict:
    seen = {}

    def noted(slot, plan, day, evidence_root, videos_root, only=None, drop_after_spin=None, **kwargs):
        seen.update(root=evidence_root, videos=videos_root, **kwargs)
        return 0

    monkeypatch.setattr("run_bonuses.run_bonuses", noted)
    assert bonuses.main(argv) == 0
    return seen


def test_the_options_of_a_purchase_reach_the_runs(tmp_path, monkeypatch):
    seen = _main_of_run_bonuses(monkeypatch, ["slot_santas_jugs", "--pause", "20", "--evidence", str(tmp_path), "--viewport", "1280x720"])

    assert seen == {"root": tmp_path, "videos": tmp_path / "videos", "pause": 20, "viewport": "1280x720"}


def test_a_purchase_without_options_uses_the_queue_screen_and_the_usual_folders(monkeypatch):
    seen = _main_of_run_bonuses(monkeypatch, ["slot_milk"])

    assert seen == {"root": inventory.EVIDENCE_ROOT, "videos": bonuses.VIDEOS_ROOT, "pause": PAUSE_S, "viewport": "1920x1080"}


def test_a_purchase_presses_whole_names_on_the_given_screen_after_the_given_pause(tmp_path):
    fake, pauses = FakeCapture(), []

    code = bonuses.run_bonuses(SLOT, PLAN, "2026-12-23", tmp_path / "evidence", tmp_path / "videos", capture=fake,
                               sleep=pauses.append, log=lambda line: None, pause=20, viewport="1920x1080")

    assert code == 0
    for _, _, extra in fake.calls:
        assert "--exact-press" in extra
        assert extra[extra.index("--viewport") + 1] == "1920x1080"
    assert len(pauses) == 1 and 15 <= pauses[0] <= 20


def _buy(tmp_path: Path, plan_mode: str, recorded_mode: str) -> tuple[int, str, FakeCapture]:
    plan = {"open": "Buy Bonus", "buys": {"standard": {"price": "10 USD", "mode": plan_mode}}}
    fake, lines = FakeCapture(mode=recorded_mode), []
    code = bonuses.run_bonuses(SLOT, plan, "2026-12-23", tmp_path / "evidence", tmp_path / "videos", capture=fake,
                               sleep=lambda seconds: None, log=lines.append)
    return code, "\n".join(lines), fake


def test_a_purchase_of_another_mode_fails(tmp_path):
    code, output, _ = _buy(tmp_path, "buy_std", "buy_x")

    assert code == 1 and "mode=buy_x, the plan says buy_std" in output


def test_a_purchase_of_the_planned_mode_passes_and_presses_the_price(tmp_path):
    code, output, fake = _buy(tmp_path, "buy_x", "buy_x")

    assert code == 0 and "standard: bought mode=buy_x" in output
    assert fake.calls[0][2][:2] == ("--press", "Buy Bonus|10 USD")


@pytest.mark.parametrize(("extra", "expected"), [((), 1200), (("--press", "Buy Bonus|10 USD", "--exact-press"), 1800)])
def test_a_purchase_run_waits_longer(tmp_path, monkeypatch, extra, expected):
    seen = []

    def fake_run(command, **kwargs):
        seen.append(kwargs["timeout"])
        return subprocess.CompletedProcess(command, 0, stdout='{"requests": 1}\n')

    monkeypatch.setattr(inventory.subprocess, "run", fake_run)

    inventory.live_capture(SLOT, tmp_path, 0, extra)

    assert seen == [expected]


def test_manual_spins_are_asked_by_flag_and_by_the_plan_of_the_slot(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(kwargs) or 0)
    assert live.main(["slot_milk", "--manual-spins"]) == 0
    assert seen["extra"] == ("--manual-spins",)

    for plan, expected in ((PLAN, False), (PLAN | {"manualSpins": True}, True)):
        fake = FakeCapture()
        bonuses.run_bonuses(SLOT, plan, "2026-12-22", tmp_path / str(expected), tmp_path / "videos", capture=fake,
                            sleep=lambda seconds: None, log=lambda line: None)
        assert fake.calls and all(("--manual-spins" in extra) is expected for _, _, extra in fake.calls)

def test_double_adds_no_spins(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(spins=spins, **kwargs) or 0)

    assert live.main(["slot_milk", "--press", "@956,882", "--double", "10 USD", "--exact-press", "--evidence", str(tmp_path)]) == 0

    assert seen["spins"] == 0
    assert seen["extra"] == ("--press", "@956,882", "--double", "10 USD", "--exact-press")


def test_double_with_spins_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("run_live.run_live", lambda *args, **kwargs: pytest.fail("a run was started"))

    assert live.main(["slot_milk", "--double", "Spin", "--spins", "2", "--evidence", str(tmp_path)]) == 2
    assert "--double" in capsys.readouterr().err


def test_a_run_on_the_phone_is_marked_in_its_folder(monkeypatch):
    seen = {}
    monkeypatch.setattr("run_live.run_live", lambda slot, spins, day, root, **kwargs: seen.update(kwargs) or 0)

    assert live.main(["slot_milk", "--android"]) == 0

    assert seen == {"extra": ("--android",), "label": "android"}


def test_the_phone_gets_no_window_flag(tmp_path):
    command = inventory.capture_command(SLOT, tmp_path, 3, ("--android",))

    assert "--android" in command and "--headed" not in command
