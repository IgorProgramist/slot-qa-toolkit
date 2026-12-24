"""Third review: inputs where the game or the file is wrong and a tool still said match, clean or exit 0."""

import base64
import io
import json
import re
from pathlib import Path

import pytest

from common.evidence_scan import scan_folder
from common.verdicts import Verdict
from config_check import missed
from config_check.facts import check_observed_wins
from report_build import full
from round_checker.checker import check_round
from round_checker.tests.mutants import mutate_ack, real_round
from run_slice import analyse


def _by_id(findings):
    return {f.id: f for f in findings}


def _win_step(data):
    return next(s for s in data["round"]["state"] if s.get("type") == "winInfo")


@pytest.mark.parametrize("change", [{"bet": 5.0, "stake": 5.0}, {"mode": "bonus"}])
def test_a_bet_or_mode_the_client_did_not_ask_for_is_a_mismatch(change) -> None:
    spin, finished, config, before = real_round()
    taken = mutate_ack(spin, lambda data: data.update(change))
    assert _by_id(check_round(taken, finished, config, before))["RJ-3"].verdict is Verdict.MISMATCH


def test_a_step_that_pays_more_than_its_own_wins_is_a_mismatch() -> None:
    spin, finished, config, before = real_round()

    def overpay(data):
        _win_step(data)["totalWin"] += 5
        for step in data["round"]["state"]:
            if step.get("type") == "finalWin":
                step["amount"] += 5
        data["win"] += 5

    findings = _by_id(check_round(mutate_ack(spin, overpay), finished, config, before))
    assert findings["RJ-10"].verdict is Verdict.MISMATCH


def test_a_win_of_a_symbol_the_game_does_not_have_is_a_mismatch() -> None:
    spin, _, config, _ = real_round()
    extra = mutate_ack(spin, lambda data: _win_step(data)["wins"].append({"symbol": "ZZZ", "kind": 3, "win": 50.0}))
    assert [f.verdict for f in check_observed_wins([extra], config) if "ZZZ" in f.id] == [Verdict.MISMATCH]


def _recording(tmp_path, change):
    """A copy of the real fixture recording with the spin answer changed."""
    from common.config import FIXTURE_PATH

    lines = []
    for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines():
        frame = json.loads(line)
        payload = frame["payload"]
        if payload.startswith("43") and '"event":"spin"' in payload:
            cut = payload.index("[")
            body = json.loads(payload[cut:])
            change(body[0])
            frame["payload"] = payload[:cut] + json.dumps(body, separators=(",", ":"))
        lines.append(json.dumps(frame))
    path = tmp_path / "frames.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a_refused_spin_is_not_counted_as_a_checked_round(tmp_path) -> None:
    def refuse(envelope):
        envelope.clear()
        envelope.update({"event": "spin", "status": False, "code": "error"})

    findings, _, rounds = analyse(_recording(tmp_path, refuse))
    assert rounds == 0
    assert any(f.id.startswith("REFUSED") and f.verdict is Verdict.NOT_OBSERVED for f in findings)


def test_a_line_on_the_board_that_was_not_paid_shows_in_the_round_report(tmp_path) -> None:
    def forget(envelope):
        data = envelope["data"]
        data["round"]["state"].remove(_win_step(data))
        for step in data["round"]["state"]:
            for key in ("amount", "win", "totalWin"):
                if key in step:
                    step[key] = 0
        data["win"], data["round"]["multiplier"] = 0, 0

    findings, _, _ = analyse(_recording(tmp_path, forget))
    assert any(f.id.startswith("MISSED") and f.verdict is Verdict.MISMATCH for f in findings)


def test_the_missed_win_command_fails_when_it_checked_nothing() -> None:
    assert missed.main([]) == 2


def test_the_missed_win_command_fails_on_a_difference(tmp_path) -> None:
    def forget(envelope):
        data = envelope["data"]
        data["round"]["state"].remove(_win_step(data))

    _recording(tmp_path, forget)
    assert missed.main([str(tmp_path)]) == 1


@pytest.mark.parametrize(
    "text",
    [
        "GET https://host/session/" + "a1b2c3d4e5" * 3 + "/spin",
        "token " + "eyJ" + "hbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "dozjgNryP4J3jVmNHl0w5N",
        '{"jwt":"abcdef123456"}',
        '{"password":"hunter2hunter2"}',
        '{"private_key":"MIIEvQIBADANBg"}',
        '{"auth":"abcdef123456"}',
    ],
)
def test_the_scanner_sees_more_forms_of_a_secret(tmp_path, text) -> None:
    (tmp_path / "frames.jsonl").write_text(text, encoding="utf-8")
    assert scan_folder(tmp_path)


def test_report_pictures_are_embedded_small(tmp_path) -> None:
    from PIL import Image

    path = tmp_path / "shot.png"
    Image.effect_noise((1920, 1080), 60).convert("RGB").save(path)
    html = full._image(path)
    kind, data = re.search(r"data:image/(\w+);base64,([^\"]+)", html).groups()
    with Image.open(io.BytesIO(base64.b64decode(data))) as small:
        assert (kind, small.width) == ("jpeg", 1600)
    assert len(data) < path.stat().st_size / 2


def test_the_missed_win_numbers_in_the_report_come_from_the_recordings() -> None:
    base = Path(__file__).resolve().parents[2]
    boards = 0
    for path in sorted(base.glob("06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence/*/*/frames.jsonl")):
        if path.stat().st_size:
            spins, config = missed.load(path)
            boards += missed.checked_boards(spins, config) if config else 0
    said = (base / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports/report_content.json").read_text(encoding="utf-8")
    assert re.search(rf"(?<!\d){boards} записаних полів", said), boards
    assert "148 з 151" not in said and "168 виграшів" not in said, "hand-typed tool results go stale"


def test_the_report_command_fails_when_no_spin_was_answered(tmp_path) -> None:
    from run_slice import main

    def refuse(envelope):
        envelope.clear()
        envelope.update({"event": "spin", "status": False})

    assert main([str(_recording(tmp_path, refuse)), "slot_milk", str(tmp_path)]) == 1
