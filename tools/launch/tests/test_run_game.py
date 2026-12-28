"""F07 T10: one click tests one game (or all) and leaves a folder a person can read. No live call here."""

import shutil
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
BASE = TOOLS.parent
sys.path.insert(0, str(TOOLS))

from launch import run_game  # noqa: E402
from launch.run_game import main  # noqa: E402
from launch.setup_check import main as setup  # noqa: E402
from slot_inventory.inventory import CaptureRun, load_slots, SLOTS_PATH  # noqa: E402

RECORDING = BASE / "tools/testdata/testing" / "real_samples" / "frames_milk_runners_2026-12-21.jsonl"


def recorded(exit_code: int = 0, asked: list | None = None):
    def capture(slot, out_dir: Path, spins: int = 0, extra: tuple = ()) -> CaptureRun:
        if asked is not None:
            asked.append((slot.slug, spins, extra))
        (Path(out_dir) / "screenshots").mkdir(parents=True)
        (Path(out_dir) / "screenshots" / "01_start.png").write_bytes(b"\x89PNG")
        if exit_code == 0:
            shutil.copyfile(RECORDING, Path(out_dir) / "frames.jsonl")
        return CaptureRun(exit_code, 3, "HTTP 429 x" if exit_code == 5 else "")

    return capture


def test_one_game_leaves_a_folder_with_pictures_report_summary_and_log(tmp_path) -> None:
    out = tmp_path / "Мої прогони тут"
    asked: list = []

    code = main(["slot_milk", "--out", str(out)], capture=recorded(asked=asked), sleep=lambda s: None)

    (folder,) = (out / "slot_milk").iterdir()
    assert code == 0, (folder / "run.log").read_text(encoding="utf-8")
    assert {p.name for p in folder.iterdir()} >= {"screenshots", "summary.html", "report.html", "frames.jsonl", "run.log"}
    summary = (folder / "summary.html").read_text(encoding="utf-8")
    assert "slot_milk" in summary and "screenshots/01_start.png" in summary and "report.html" in summary
    assert asked[0][1] == 3 and "--keep-screenshots" in asked[0][2]


@pytest.mark.parametrize("capture_exit, code", [(1, 2), (5, 5)])
def test_a_failed_capture_says_why_by_its_exit_code(tmp_path, capture_exit: int, code: int) -> None:
    assert main(["slot_milk", "--out", str(tmp_path)], capture=recorded(capture_exit), sleep=lambda s: None) == code


def test_all_runs_every_slot_and_stops_on_a_refusal_of_the_server(tmp_path) -> None:
    asked: list = []
    main(["all", "--out", str(tmp_path / "ok")], capture=recorded(asked=asked), sleep=lambda s: None)
    assert [slot for slot, _, _ in asked] == [slot.slug for slot in load_slots(SLOTS_PATH)]

    refused: list = []
    assert main(["all", "--out", str(tmp_path / "no")], capture=recorded(5, refused), sleep=lambda s: None) == 5
    assert len(refused) == 1


def test_an_unknown_game_cannot_start(tmp_path) -> None:
    assert main(["slot_nope", "--out", str(tmp_path)], capture=recorded(), sleep=lambda s: None) == 2


CMDS = sorted((BASE / "auto_testing_launch").glob("*.cmd"))


def test_there_is_a_launcher_per_game_one_for_all_and_a_setup() -> None:
    wanted = {f"run_{slot.slug.removeprefix('slot_')}.cmd" for slot in load_slots(SLOTS_PATH)} | {"run_all.cmd", "setup.cmd"}

    assert {path.name for path in CMDS} == wanted


@pytest.mark.parametrize("path", CMDS, ids=lambda p: p.name)
def test_a_launcher_works_from_any_folder_with_any_path(path: Path) -> None:
    raw = path.read_bytes()

    assert not raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\r\n") == raw.count(b"\n") > 0
    text = raw.decode("utf-8")
    assert "chcp 65001" in text and 'cd /d "%~dp0"' in text and "pause" in text
    if path.name != "setup.cmd":
        slot = "all" if path.name == "run_all.cmd" else "slot_" + path.stem.removeprefix("run_")
        assert f'"%~dp0..\\tools\\launch\\run_game.py" {slot} --out "%~dp0..\\results"' in text


def test_setup_installs_nothing_when_everything_is_there() -> None:
    ran: list = []

    assert setup(have=lambda what: True, run=lambda cmd, **kwargs: ran.append(cmd) or 0) == 0
    assert ran == []


def test_setup_installs_only_what_is_missing() -> None:
    ran: list = []

    setup(have=lambda what: what != "npm packages", run=lambda cmd, **kwargs: ran.append(cmd) or 0)

    assert len(ran) == 1 and "install" in ran[0] and any("npm" in part for part in ran[0])


def test_setup_says_in_words_when_node_is_not_there(monkeypatch) -> None:
    import launch.setup_check as check

    def missing(*_args, **_kwargs):
        raise FileNotFoundError("node")

    monkeypatch.setattr(check.subprocess, "run", missing)
    assert check.present("chromium") is False


def test_setup_installs_the_npm_packages_where_the_package_lists_them(tmp_path) -> None:
    from launch.setup_check import PYTHON, node_root

    ws = tmp_path / "tools" / "ws_capture"
    ws.mkdir(parents=True)
    (ws / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    assert node_root(ws) == ws  # nothing lists dependencies above: the folder of the scripts
    (tmp_path / "package.json").write_text('{"dependencies": {"playwright": "1"}}', encoding="utf-8")
    assert node_root(ws) == tmp_path
    assert {"rapidocr", "onnxruntime"} <= set(PYTHON.values())


def test_a_machine_without_a_graphics_card_plays_in_a_real_window_of_its_virtual_screen() -> None:
    # live-demo #1: software WebGL without a window, the game never took the Spin click (NO_SPIN_ACK)
    assert run_game.options("linux", {"DISPLAY": ":99"}) == ("--keep-screenshots",)
    assert run_game.options("win32", {}) == run_game.options("linux", {}) == ("--keep-screenshots", "--viewport", "1280x720")
