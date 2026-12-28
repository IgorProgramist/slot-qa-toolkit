import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from common.config import FIXTURE_PATH
from common.frames import ContractError
from common.verdicts import Verdict
from run_slice import analyse, run_slice

RUN_SLICE = Path(__file__).resolve().parents[1] / "run_slice.py"


def _mismatches(findings) -> list[str]:
    return [f.id for f in findings if f.verdict is Verdict.MISMATCH]


def _two_round_frames(tmp_path: Path) -> Path:
    """The real fixture plus a second synthetic round (seq 53-56): balance chain 25001.15 -> 25000.65 (+0.1) -> 25000.25."""
    lines = [json.loads(line) for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()]
    real_ack = next(f["payload"] for f in lines if f["seq"] == 36)  # 43/slot,14[{...}]
    spin_ack = copy.deepcopy(json.loads(real_ack[len("43/slot,14"):])[0])
    data = spin_ack["data"]
    data.update(ulid="U2", win=0.0)
    data["fair"]["nonce"] += 1  # the next bet of a session has the next nonce
    data["player"]["balance"] = 25000.25
    data["round"].update(multiplier=0, state=[])
    template = lines[-1]

    def frame(seq: int, direction: str, payload: str) -> dict:
        return {**template, "seq": seq, "dir": direction, "payload": payload}

    lines += [
        frame(53, "out", '42/slot,100["spin",{"bet":0.5,"mode":"base","ulid":"U2"}]'),
        frame(54, "in", "43/slot,100" + json.dumps([spin_ack], separators=(",", ":"))),
        frame(55, "out", '42/slot,101["round_finished",{"ulid":"U2"}]'),
        frame(56, "in", '43/slot,101[{"event":"round_finished","status":true,"code":"success","message":"Ok"}]'),
    ]
    path = tmp_path / "two_rounds.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return path


def test_slice_on_the_real_fixture_builds_a_report_with_no_mismatch(tmp_path: Path) -> None:
    report = run_slice(FIXTURE_PATH, "slot_milk", tmp_path / "out")
    html = report.read_text(encoding="utf-8")
    assert report == tmp_path / "out" / "report.html"
    assert 'data-verdict="mismatch"' not in html
    assert 'data-verdict="match"' in html and "RJ-9" in html and "WIN L3x3" in html
    assert hashlib.sha256(FIXTURE_PATH.read_bytes()).hexdigest() in html
    assert "ігрові гроші" in html, "game.funMode is true in the fixture"
    assert "User344094" not in html


def test_slice_fails_loudly_on_a_broken_frames_file(tmp_path: Path) -> None:
    broken = tmp_path / "broken.jsonl"
    lines = FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
    broken.write_text("\n".join(lines[:5] + lines[6:]) + "\n", encoding="utf-8")  # seq 5 missing: a gap
    with pytest.raises(ContractError, match="gap"):
        run_slice(broken, "slot_milk", tmp_path / "out")
    assert not (tmp_path / "out" / "report.html").exists()


def test_slice_refuses_frames_without_initial_state(tmp_path: Path) -> None:
    lines = FIXTURE_PATH.read_text(encoding="utf-8").splitlines()[:3]  # handshake and the CONNECT only
    short = tmp_path / "short.jsonl"
    short.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="initial_state"):
        run_slice(short, "slot_milk", tmp_path / "out")


def test_balance_chain_over_two_rounds_is_clean_and_rj5b_is_now_observed(tmp_path: Path) -> None:
    """balance_before of round 2 = previous ACK balance + previous win; round 1 gets its balance after round_finished from round 2's ACK."""
    findings, *_ = analyse(_two_round_frames(tmp_path))
    assert _mismatches(findings) == []
    by_id = {f.id: f for f in findings}
    assert by_id["RJ-5b #1"].verdict is Verdict.MATCH
    assert by_id["RJ-5b #2"].verdict is Verdict.NOT_OBSERVED  # no third spin
    assert by_id["RJ-5a #2"].verdict is Verdict.MATCH


def test_balance_chain_catches_a_double_credit_in_round_one(tmp_path: Path) -> None:
    path = _two_round_frames(tmp_path)
    text = path.read_text(encoding="utf-8").replace("25000.25", "25000.35")  # round 2 balance too high by the win
    path.write_text(text, encoding="utf-8")
    findings, *_ = analyse(path)
    assert "RJ-5b #1" in _mismatches(findings)


def test_an_unanswered_spin_does_not_crash_and_is_not_observed(tmp_path: Path) -> None:
    path = _two_round_frames(tmp_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    template = json.loads(lines[-1])
    lines.append(json.dumps({**template, "seq": 57, "dir": "out", "payload": '42/slot,102["spin",{"bet":0.5,"mode":"base","ulid":"U3"}]'}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    findings, *_ = analyse(path)
    by_id = {f.id: f for f in findings}
    assert by_id["RJ-9 #3"].verdict is Verdict.NOT_OBSERVED and by_id["RJ-5a #3"].verdict is Verdict.NOT_OBSERVED
    assert _mismatches(findings) == []


def test_a_spin_ack_without_win_stops_the_balance_chain_not_the_run(tmp_path: Path) -> None:
    path = _two_round_frames(tmp_path)
    original = path.read_text(encoding="utf-8")
    text = original.replace('\\"win\\":0.0,', "")  # the synthetic round-2 ACK is JSON inside a JSON string
    assert text != original, "the seeded edit must change the file"
    path.write_text(text, encoding="utf-8")
    findings, *_ = analyse(path)
    assert {f.id: f.verdict for f in findings}["RJ-4 #2"] is Verdict.NOT_OBSERVED


def test_main_returns_codes_in_process(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from run_slice import main

    assert main([]) == 2
    assert main([str(FIXTURE_PATH), "slot_milk", str(tmp_path / "o")]) == 0
    assert "report.html" in capsys.readouterr().out
    assert main([str(tmp_path / "ghost.jsonl"), "slot_milk", str(tmp_path / "o2")]) == 1


def test_a_missing_round_finished_stops_the_balance_chain_instead_of_a_false_mismatch(tmp_path: Path) -> None:
    """Without round_finished the win is not known to be credited: the next round has no balance before (not_observed)."""
    path = _two_round_frames(tmp_path)
    text = path.read_text(encoding="utf-8").replace("round_finished\\\",{\\\"ulid\\\":\\\"01MACFGZVMEXBZWP9NYWPB68BF", "round_finished\\\",{\\\"ulid\\\":\\\"OTHER")
    assert text != path.read_text(encoding="utf-8"), "the seeded edit must change the file"
    path.write_text(text, encoding="utf-8")
    findings, *_ = analyse(path)
    by_id = {f.id: f for f in findings}
    assert by_id["RJ-5a #2"].verdict is Verdict.NOT_OBSERVED
    assert by_id["CHAIN #2"].verdict is Verdict.NOT_OBSERVED
    assert "balance chain broken" in by_id["CHAIN #2"].note
    assert _mismatches(findings) == []


def test_every_evidence_file_next_to_the_frames_is_hashed_in_the_report(tmp_path: Path) -> None:
    folder = tmp_path / "ev"
    folder.mkdir()
    (folder / "frames.jsonl").write_bytes(FIXTURE_PATH.read_bytes())
    for name in ("http_errors.txt", "aria_snapshot.txt", "diagnostics.txt"):
        (folder / name).write_text("403 host/path\n", encoding="utf-8")
    html = run_slice(folder / "frames.jsonl", "slot_milk", folder).read_text(encoding="utf-8")
    for name in ("frames.jsonl", "http_errors.txt", "aria_snapshot.txt", "diagnostics.txt"):
        assert name in html
    assert html.count("<tr><td>report.html</td>") == 0, "the report does not hash itself"


def test_cli_runs_under_isolated_python(tmp_path: Path) -> None:
    """Under -I the script folder is not on sys.path: run_slice.py inserts its own parent."""
    run = subprocess.run(
        [sys.executable, "-I", str(RUN_SLICE), str(FIXTURE_PATH), "slot_milk", str(tmp_path / "cli_out")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,
    )
    assert run.returncode == 0, run.stderr
    assert (tmp_path / "cli_out" / "report.html").is_file()
    assert "report.html" in run.stdout


def test_cli_exits_nonzero_with_a_named_error_on_a_broken_file(tmp_path: Path) -> None:
    broken = tmp_path / "broken.jsonl"
    broken.write_text("not json\n", encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-I", str(RUN_SLICE), str(broken), "slot_milk", str(tmp_path / "o")],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert run.returncode == 1 and "ContractError" in run.stderr


def test_a_malformed_round_finished_request_does_not_crash_the_report(tmp_path):
    """Reviewer H3."""
    path = _two_round_frames(tmp_path)
    text = path.read_text(encoding="utf-8")
    old, new = '\\"round_finished\\",{', '\\"round_finished\\",[\\"x\\"],{'
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    findings, *_ = analyse(path)

    assert findings


def test_the_numbers_the_game_states_twice_are_compared_in_every_run():
    """Reviewer G idea 3: check_second_sources existed, was tested and no run called it."""
    findings, *_ = analyse(FIXTURE_PATH)

    checked = {f.id: f.verdict.value for f in findings if f.id.startswith("SRC ")}
    assert checked["SRC build"] == "match" and checked["SRC max_win"] == "match"


def test_every_run_checks_the_announced_seed_hash_and_the_nonce():
    """REL-9: the fairness commitment is part of every report."""
    lines = Path(__file__).resolve().parents[2] / "tools/testdata/testing" / "real_samples" / "frames_glifo_freespins_2026-12-22.jsonl"

    findings, *_ = analyse(lines)

    assert {f.id: f.verdict.value for f in findings if f.id.startswith("FAIR ")}["FAIR announced hash"] == "match"
