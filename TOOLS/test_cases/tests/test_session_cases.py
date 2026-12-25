import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa: E402
import session_cases  # noqa: E402
from testcase_gen.generate import generate_cases  # noqa: E402


def _run(root: Path, kind: str, *files: str) -> Path:
    folder = root / kind / "slot_milk" / f"2026-12-25_{kind}"
    (folder / "screenshots").mkdir(parents=True)
    for name in files:
        Image.new("RGB", (32, 18)).save(folder / "screenshots" / name)
    return folder


def test_each_run_gives_its_case_a_verdict_with_a_picture(tmp_path) -> None:
    drop = _run(tmp_path, "drop", "10_round_over.png")
    (drop / "reconnect.json").write_text(json.dumps({"roundOpenAtCut": True, "reconnected": True}), encoding="utf-8")
    _run(tmp_path, "second", "10_second_window_first.png")
    rows = session_cases.rows("slot_milk", tmp_path, tmp_path, lambda picture: "Limit on active sessions!")
    assert [(r["case_key"], r["status"]) for r in rows] == [("reconnect|REL-8.5|network", "pass"), ("reconnect|CS-2; force_disconnect", "pass")]
    assert all((tmp_path / r["picture"]).is_file() for r in rows)


def test_no_window_text_is_a_fail_and_an_unfinished_run_gives_no_verdict(tmp_path) -> None:
    drop = _run(tmp_path, "drop", "10_round_over.png")
    (drop / "reconnect.json").write_text(json.dumps({"roundOpenAtCut": False, "reconnected": True}), encoding="utf-8")
    _run(tmp_path, "second", "10_second_window_first.png")
    rows = session_cases.rows("slot_milk", tmp_path, tmp_path, lambda picture: "BALANCE 25,000")
    assert [(r["case_key"], r["status"]) for r in rows] == [("reconnect|CS-2; force_disconnect", "fail")]


def test_the_keys_are_keys_of_real_cases() -> None:
    [slot] = [s for s in kit.slots() if s.name == "slot_milk"]
    keys = {c["key"] for c in generate_cases(slot.name, slot.data, slot.langs.get("en"), sorted(slot.langs))}
    assert {session_cases.NETWORK, session_cases.SECOND, "balance|REL-1.7"} <= keys
