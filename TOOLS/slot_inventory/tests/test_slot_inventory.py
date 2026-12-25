"""T6b inventory runner: one config-only capture per slot, one row per slot, stop on the first failed capture."""

import copy
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import load_initial_state_data
from slot_inventory.inventory import (
    COLUMNS,
    CaptureRun,
    InventoryError,
    Slot,
    capture_command,
    live_capture,
    load_slots,
    parse_capture_output,
    read_initial_data,
    run_inventory,
    summarise,
)

TOOLS = Path(__file__).resolve().parents[2]


def _slot(slug: str) -> Slot:
    return Slot(slug, f"https://atata.games/games/{slug}/play")  # guard-allow


def _write_frames(out_dir: Path, data: dict) -> None:
    """A minimal capture: the initial_state request and its ACK, as the real game sends them."""
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = [
        ("out", '42/slot,0["initial_state",{}]'),
        ("in", "43/slot,0" + json.dumps([{"event": "initial_state", "data": data}])),
    ]
    lines = [
        json.dumps({"seq": i, "ts": None, "dir": d, "url": "wss://x/socket.io/", "payload": p})
        for i, (d, p) in enumerate(frames)
    ]
    (out_dir / "frames.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


class FakeCapture:
    """Stands for the node capture: writes frames like a good run, or returns the exit code of a failed one."""

    def __init__(self, data: dict, failures: dict[str, int] | None = None) -> None:
        self.data, self.failures, self.calls = data, failures or {}, []

    def __call__(self, slot: Slot, out_dir: Path) -> CaptureRun:
        self.calls.append(slot.slug)
        if slot.slug in self.failures:
            return CaptureRun(self.failures[slot.slug], None, "GATE_TIMEOUT: the game did not open")
        _write_frames(out_dir, self.data)
        return CaptureRun(0, 41, "")


def _run(tmp_path: Path, slots: list[Slot], fake: FakeCapture, pauses: list[float]) -> tuple[list[dict], int]:
    return run_inventory(
        slots, tmp_path / "evidence", "2026-12-22", tmp_path / "inventory.csv", capture=fake, sleep=pauses.append,
        log=lambda line: None,
    )


def test_load_slots_reads_the_committed_public_list_of_12_slots():
    slots = load_slots(TOOLS / "ws_capture" / "slots.public.json")

    assert len(slots) == 12
    assert slots[0] == _slot("slot_milk")
    assert len({s.slug for s in slots}) == 12


@pytest.mark.parametrize(
    "url",
    [
        "https://atata.games/games/slot_milk/play?session=abc",  # guard-allow
        "http://atata.games/games/slot_milk/play",  # guard-allow
        "https://api.spingogames.com/lobby/game",  # guard-allow
        "https://atata.games/games/slot_glifo/play",  # guard-allow
    ],
)
def test_load_slots_rejects_anything_but_the_public_page_of_that_slug(tmp_path, url):
    path = tmp_path / "slots.json"
    path.write_text(json.dumps({"slots": [{"slug": "slot_milk", "url": url}]}), encoding="utf-8")

    with pytest.raises(InventoryError):
        load_slots(path)


@pytest.mark.parametrize("slug", ["../x", "Slot Milk", ""])
def test_load_slots_rejects_a_slug_that_is_not_a_folder_name(tmp_path, slug):
    path = tmp_path / "slots.json"
    path.write_text(
        json.dumps({"slots": [{"slug": slug, "url": f"https://atata.games/games/{slug}/play"}]}), encoding="utf-8"  # guard-allow
    )

    with pytest.raises(InventoryError):
        load_slots(path)


def test_summarise_milk_runners_from_the_real_config():
    row = summarise("slot_milk", load_initial_state_data())

    assert row["model"] == "4x4_24_lines"
    assert row["version"] == "0.2.0"
    assert row["build"] == "38156b41842a"
    assert row["rtp"] == "0.96"
    assert row["volatility"] == "medium"
    assert row["grid"] == "4x[4, 4, 4, 4]"
    assert row["lines_ways"] == "24 lines"
    assert row["bonus_kinds"] == "freeSpins"
    assert row["buy_modes"] == "bonus_standard 20.0; bonus_premium 30.0; bonus_luxury 60.0"
    assert row["gamble"] == "3"
    assert row["parse"] == "ok"


def test_summarise_a_ways_slot_reports_ways_not_zero_lines():
    data = copy.deepcopy(load_initial_state_data())
    data["game"]["settings"]["paylines"] = []
    data["game"]["settings"]["ways"] = 256

    assert summarise("slot_joker_256_ways", data)["lines_ways"] == "256 ways"


def test_summarise_without_paylines_or_ways_is_not_observed():
    data = copy.deepcopy(load_initial_state_data())
    del data["game"]["settings"]["paylines"]
    data["game"]["settings"]["ways"] = None

    assert summarise("slot_x", data)["lines_ways"] == "not_observed"


def test_summarise_a_config_the_parser_cannot_read_keeps_the_raw_fields_and_names_the_error():
    data = copy.deepcopy(load_initial_state_data())
    del data["game"]["settings"]["paytable"]

    row = summarise("slot_x", data)

    assert row["parse"] == "ConfigError: initial_state data is missing game.settings.paytable"
    assert row["model"] == "4x4_24_lines"


def test_read_initial_data_is_none_when_the_capture_holds_no_initial_state(tmp_path):
    (tmp_path / "frames.jsonl").write_text("", encoding="utf-8")

    assert read_initial_data(tmp_path / "frames.jsonl") is None
    assert read_initial_data(tmp_path / "absent.jsonl") is None


def test_run_waits_120_s_between_live_captures_and_writes_one_row_per_slot(tmp_path):
    fake, pauses = FakeCapture(load_initial_state_data()), []

    rows, exit_code = _run(tmp_path, [_slot("slot_a"), _slot("slot_b"), _slot("slot_c")], fake, pauses)

    assert exit_code == 0
    assert fake.calls == ["slot_a", "slot_b", "slot_c"]
    assert pauses == [120, 120]
    assert [r["status"] for r in rows] == ["ok", "ok", "ok"]
    assert rows[0]["requests"] == "41"
    with (tmp_path / "inventory.csv").open(encoding="utf-8", newline="") as handle:
        written = list(csv.DictReader(handle))
    assert [r["slot"] for r in written] == ["slot_a", "slot_b", "slot_c"]
    assert list(written[0]) == list(COLUMNS)


def test_run_stops_at_the_first_failed_capture(tmp_path):
    fake = FakeCapture(load_initial_state_data(), failures={"slot_b": 3})

    rows, exit_code = _run(tmp_path, [_slot("slot_a"), _slot("slot_b"), _slot("slot_c")], fake, [])

    assert exit_code == 1
    assert fake.calls == ["slot_a", "slot_b"]
    assert rows[-1]["status"] == "failed (exit 3): GATE_TIMEOUT: the game did not open"
    assert "slot_b" in (tmp_path / "inventory.csv").read_text(encoding="utf-8")


def test_an_exit_0_without_initial_state_is_a_failure(tmp_path):
    rows, exit_code = _run(tmp_path, [_slot("slot_a")], lambda slot, out: CaptureRun(0, 3, ""), [])

    assert exit_code == 1
    assert rows[0]["status"] == "failed (exit 0): no initial_state ACK in frames.jsonl"


def test_a_second_run_reuses_captured_slots_and_keeps_the_request_count(tmp_path):
    slots = [_slot("slot_a"), _slot("slot_b")]
    data = load_initial_state_data()
    _run(tmp_path, slots, FakeCapture(data, failures={"slot_b": 3}), [])
    for frames in (tmp_path / "evidence").glob("*/*/frames.jsonl"):
        os.utime(frames, (0, 0))  # the earlier live run is long ago
    second, pauses = FakeCapture(data), []

    rows, exit_code = _run(tmp_path, slots, second, pauses)

    assert exit_code == 0
    assert second.calls == ["slot_b"]
    assert pauses == []
    assert rows[0]["requests"] == "41"


def test_http_403_observations_of_a_run_are_counted(tmp_path):
    out = tmp_path / "evidence" / "slot_a" / "2026-12-22_inventory"
    _write_frames(out, load_initial_state_data())
    (out / "http_errors.txt").write_text("403 host/a.avif\n403 host/b.avif\n", encoding="utf-8")

    rows, _ = _run(tmp_path, [_slot("slot_a")], FakeCapture({}), [])

    assert rows[0]["http_403_until_config"] == "2"


def test_the_capture_command_is_config_only_in_gate_mode(tmp_path):
    command = capture_command(_slot("slot_milk"), tmp_path)

    assert command[0] == "node"
    assert command[1].endswith("capture.mjs")
    assert command[command.index("--spins") + 1] == "0"
    assert command[command.index("--page-url") + 1] == "https://atata.games/games/slot_milk/play"  # guard-allow
    assert command[command.index("--out") + 1] == str(tmp_path)
    assert {"--headed", "--wait-for-gate", "--aria-snapshot"} <= set(command)


def test_a_phone_profile_runs_without_a_window(tmp_path):
    # Live 2026-12-22: in a visible window the iPhone run drew the game in a 163 px strip; without one it was whole.
    command = capture_command(_slot("slot_milk"), tmp_path, extra=("--device", "iPhone 13"))

    assert "--headed" not in command
    assert command[command.index("--device") + 1] == "iPhone 13"


def test_a_run_with_a_given_viewport_shows_no_window(tmp_path):
    # A queue of live runs must not pop windows over the person at the computer.
    command = capture_command(_slot("slot_milk"), tmp_path, extra=("--viewport", "1920x1080"))

    assert "--headed" not in command


def test_summarise_names_the_extra_mechanics_that_are_present():
    data = copy.deepcopy(load_initial_state_data())
    data["pots"] = {"mini": 1}
    data["game"]["settings"]["ante"] = None
    data["game"]["settings"]["antes"] = [{"mode": "ante"}]

    assert summarise("slot_x", data)["extras"] == "antes, pots"


def test_summarise_writes_a_null_field_as_empty_not_as_the_word_none():
    data = copy.deepcopy(load_initial_state_data())
    data["game"]["math"]["build"] = None
    data["game"]["math"]["volatility"] = None

    row = summarise("slot_x", data)

    assert (row["build"], row["volatility"]) == ("", "")


def test_summarise_gamble_switched_off():
    data = copy.deepcopy(load_initial_state_data())
    data["game"]["gambleEnabled"] = False

    assert summarise("slot_x", data)["gamble"] == "off"


def test_a_capture_that_hangs_is_a_failed_run_with_a_named_error(tmp_path, monkeypatch):
    def hang(*args, **kwargs):
        raise subprocess.TimeoutExpired("node", kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", hang)

    run = live_capture(_slot("slot_milk"), tmp_path)

    assert (run.exit_code, run.message) == (-1, "TIMEOUT: the capture did not end in 1200 s")


def test_the_time_limit_of_a_capture_covers_the_waits_of_capture_itself(tmp_path, monkeypatch):
    """Reviewer F2: gate 90 s, a person at the first Spin 300 s, a bonus 600 s."""
    seen = []
    monkeypatch.setattr(
        subprocess, "run", lambda command, **kwargs: seen.append(kwargs["timeout"]) or subprocess.CompletedProcess(command, 0, '{"requests":1}\n', "")
    )

    live_capture(_slot("slot_milk"), tmp_path, spins=3)

    assert seen[0] >= 90 + 300 + 600 + 3 * 60


def test_a_good_capture_process_gives_its_request_count(tmp_path, monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(command, 0, '{"requests":12}\n', "")
    )

    assert live_capture(_slot("slot_milk"), tmp_path) == CaptureRun(0, 12, "")


def test_frames_without_an_initial_state_ack_give_no_data(tmp_path):
    frame = {"seq": 0, "ts": None, "dir": "out", "url": "wss://x/socket.io/", "payload": '42/slot,0["initial_state",{}]'}
    (tmp_path / "frames.jsonl").write_text(json.dumps(frame) + "\n", encoding="utf-8")

    assert read_initial_data(tmp_path / "frames.jsonl") is None


def test_an_error_line_with_a_session_url_is_redacted():
    session = "a" * 64
    run = parse_capture_output(1, "", f"Error: goto https://x/lobby?session={session} failed\n")

    assert session not in run.message


def test_the_cli_runs_under_dash_i_and_names_a_bad_slot_list(tmp_path):
    bad = tmp_path / "slots.json"
    bad.write_text('{"slots": []}', encoding="utf-8")

    done = subprocess.run(
        [sys.executable, "-I", str(TOOLS / "slot_inventory" / "inventory.py"), "--slots", str(bad)],
        capture_output=True, text=True, encoding="utf-8",
    )

    assert done.returncode == 2
    assert "InventoryError: no slots" in done.stderr


def test_capture_output_gives_the_request_count_and_the_error_line():
    ok = parse_capture_output(0, '{"framesPath":"f","requests":57}\n', "Opened the slot page\n")
    failed = parse_capture_output(3, "", "Opened the slot page\nGATE_TIMEOUT: the game did not open\n")

    assert (ok.exit_code, ok.requests) == (0, 57)
    assert (failed.exit_code, failed.requests, failed.message) == (3, None, "GATE_TIMEOUT: the game did not open")


def _with_double_chance(data: dict) -> dict:
    data = copy.deepcopy(data)
    data["game"]["modes"].append({"name": "ante", "cost": 1.5, "maxBet": 10.0})
    data["game"]["settings"]["ante"] = {"mode": "ante", "cost": 1.5}
    return data


def test_a_double_chance_mode_is_not_listed_as_a_buy():
    """Review finding 11: the ante mode raises the chance, it buys nothing."""
    row = summarise("slot_milk", _with_double_chance(load_initial_state_data()))

    assert "ante" not in row["buy_modes"] and "bonus_standard 20.0" in row["buy_modes"]


def test_a_capture_that_cannot_start_is_a_failed_run(tmp_path, monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError(2, "No such file or directory", "node")

    monkeypatch.setattr(subprocess, "run", missing)

    run = live_capture(_slot("slot_milk"), tmp_path)

    assert run.exit_code == -1 and run.message.startswith("FileNotFoundError:")


@pytest.mark.parametrize("stdout", ["not json\n", "", '["a list"]\n'])
def test_a_run_without_a_result_line_is_a_failure_not_a_crash(stdout):
    """Review finding 7."""
    run = parse_capture_output(0, stdout, "")

    assert run.exit_code != 0 and "no result line" in run.message


def test_the_first_live_capture_waits_for_the_pause_of_an_earlier_live_run(tmp_path):
    """Reviewer H1: run_live and the inventory share one pause."""
    frames = tmp_path / "evidence" / "slot_z" / "2026-12-22_live" / "frames.jsonl"
    frames.parent.mkdir(parents=True)
    frames.write_text("x", encoding="utf-8")
    pauses: list[float] = []

    run_inventory([_slot("slot_a")], tmp_path / "evidence", "2026-12-22", tmp_path / "inventory.csv",
                  capture=FakeCapture(load_initial_state_data()), sleep=pauses.append, log=lambda line: None,
                  clock=lambda: frames.stat().st_mtime + 30)

    assert pauses == [90]


@pytest.mark.parametrize("game", [{"math": "x"}, {"settings": {"grid": [1, 2]}}, {"modes": ["base"]}, {"settings": {"bonusGames": ["x"]}}, "x"])
def test_a_config_of_a_strange_shape_still_gives_a_row(game):
    """Reviewers C/D and the verification review: the list must not stop on one odd slot."""
    row = summarise("slot_x", {"game": game})

    assert row["slot"] == "slot_x" and row["parse"] != "ok"


def test_the_steps_of_a_running_capture_are_shown_at_once(tmp_path, monkeypatch, capfd):
    """2026-12-22: a run that hung for 10 minutes showed nothing until it ended."""
    child = [sys.executable, "-c", "import json, sys; print('[+1 s] step: game open', file=sys.stderr); print(json.dumps({'requests': 3}))"]
    monkeypatch.setattr("slot_inventory.inventory.capture_command", lambda *args: child)

    run = live_capture(_slot("slot_milk"), tmp_path)

    assert run == CaptureRun(0, 3, "")
    assert "step: game open" in capfd.readouterr().err


def test_a_failed_capture_names_its_error_from_the_result_line():
    run = parse_capture_output(7, '{"error": "STALL: the bonus did not move"}\n', "")

    assert run == CaptureRun(7, None, "STALL: the bonus did not move")


def test_a_config_with_numbers_where_lists_belong_still_gets_a_row():
    row = summarise("slot_x", {"game": {"settings": {"paylines": 25, "antes": 3}}})

    assert (row["slot"], row["lines_ways"]) == ("slot_x", "not_observed")
