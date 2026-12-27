"""F07 T4: a recording judged against the expected file of its slot (our GDD; on the job the company's)."""

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gdd_check.check import differences, main  # noqa: E402
from gdd_check.export import expected, initial_states  # noqa: E402
from test_selfcheck import CLEAN, planted  # noqa: E402

EXPECTED = expected(CLEAN)


def codes(data: dict, against: dict = EXPECTED) -> list[str]:
    return [finding.code for finding in differences(against, data)]


def test_the_exported_file_holds_build_currency_and_the_numbers() -> None:
    assert (EXPECTED["build"], EXPECTED["currency"]) == ("abc", "USD")
    assert EXPECTED["paytable"] == {"A": {"2": 1.0, "3": 5.0}} and EXPECTED["modes"]["buy_b"] == {"cost": 40.0, "maxBet": 5.0}
    assert json.loads(json.dumps(EXPECTED)) == EXPECTED


def test_an_equal_config_gives_nothing() -> None:
    assert codes(copy.deepcopy(CLEAN)) == []


@pytest.mark.parametrize("path, value, code", [
    (("settings", "paytable"), {"A": {"2": 1.0, "3": 6.0}}, "GDD-paytable"),
    (("modes", 1, "cost"), 25.0, "GDD-modes"),
    (("modes",), CLEAN["game"]["modes"][:2], "GDD-modes"),
    (("modes",), [*CLEAN["game"]["modes"], {"name": "buy_c", "cost": 9.0, "maxBet": 10.0}], "GDD-modes"),
    (("math", "rtp"), 0.94, "GDD-rtp"),
    (("betLimits", "maxBet"), 30.0, "GDD-betLimits"),
    (("gambleMaxAttempts",), 5, "GDD-gambleMaxAttempts"),
    (("settings", "paylines"), [[0, 0, 0], [2, 2, 2]], "GDD-paylines"),
])
def test_one_changed_number_gives_one_finding(path: tuple, value: object, code: str) -> None:
    assert codes(planted(*path, value=value)) == [code]


def test_another_build_says_the_expected_file_is_old_and_nothing_else() -> None:
    assert codes(planted("math", "build", value="def")) == ["GDD-stale"]


@pytest.mark.parametrize("missing", [None, "absent"])
def test_a_number_the_gdd_does_not_give_is_not_checked(missing: str | None) -> None:
    against = copy.deepcopy(EXPECTED)
    if missing:
        del against["rtp"]
    else:
        against["rtp"] = None

    found = differences(against, CLEAN)

    assert [(f.code, f.detail) for f in found] == [("GDD-not-checked", "rtp")]


def _frames(path: Path, datas: list[dict]) -> Path:
    lines = []
    for number, data in enumerate(datas):
        ask = f'42/slot,{number}["initial_state",{{}}]'
        answer = f'43/slot,{number}{json.dumps([{"event": "initial_state", "data": data}])}'
        for direction, payload in (("out", ask), ("in", answer)):
            lines.append(json.dumps({"seq": len(lines), "ts": "2026-12-27T00:00:00.000Z", "dir": direction,
                                     "url": "wss://x/socket.io/", "payload": payload}))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_every_initial_state_of_a_recording_is_read(tmp_path) -> None:
    second = planted("currency", value="UAH")
    frames = _frames(tmp_path / "frames.jsonl", [CLEAN, second])

    assert [d["game"]["currency"] for d in initial_states(frames)] == ["USD", "UAH"]


@pytest.mark.parametrize("cost, exit_code", [(20.0, 0), (25.0, 1)])
def test_the_command_exits_1_on_a_difference(tmp_path, capsys, cost: float, exit_code: int) -> None:
    (tmp_path / "expected").mkdir()
    (tmp_path / "expected" / "slot_x.json").write_text(json.dumps({"USD": EXPECTED}), encoding="utf-8")
    _frames(tmp_path / "runs" / "one" / "frames.jsonl", [planted("modes", 1, "cost", value=cost)])

    assert main(["--expected", str(tmp_path / "expected"), "--out", str(tmp_path / "result.csv"), str(tmp_path / "runs")]) == exit_code
    assert ("GDD-modes" in (tmp_path / "result.csv").read_text(encoding="utf-8-sig")) is bool(exit_code)


def test_a_slot_without_an_expected_file_is_not_a_pass(tmp_path, capsys) -> None:
    (tmp_path / "expected").mkdir()
    (tmp_path / "expected" / "slot_x.json").write_text(json.dumps({"USD": EXPECTED}), encoding="utf-8")
    _frames(tmp_path / "runs" / "one" / "frames.jsonl", [CLEAN])
    _frames(tmp_path / "runs" / "two" / "frames.jsonl", [planted("game", value="slot_new")])

    assert main(["--expected", str(tmp_path / "expected"), "--out", str(tmp_path / "result.csv"), str(tmp_path / "runs")]) == 2
    assert "slot_new" in capsys.readouterr().out


def test_the_command_exits_2_when_nothing_was_checked(tmp_path) -> None:
    assert main(["--expected", str(tmp_path), "--out", str(tmp_path / "result.csv"), str(tmp_path)]) == 2
