"""Enough scatters must start the bonus; a bug picture named after a line must come from a run that showed the line."""

import json
import re
from pathlib import Path

from common.verdicts import Verdict
from round_checker.checker import check_round
from round_checker.tests.mutants import mutate_ack, real_round

BASE = Path(__file__).resolve().parents[2]


def _scatters(count: int):
    def plant(data: dict) -> None:
        board = data["round"]["state"][0]["board"]
        for number in range(count):
            board[number][len(board[number]) // 2] = {"name": "S", "scatter": True}

    return plant


def _by_id(spin, config, before):
    return {f.id: f for f in check_round(spin, None, config, before)}


def test_three_scatters_without_a_bonus_are_a_mismatch() -> None:
    spin, _, config, before = real_round()
    assert min(config.free_spins) == 3
    found = _by_id(mutate_ack(spin, _scatters(3)), config, before)
    assert found["RJ-11"].verdict is Verdict.MISMATCH


def test_two_scatters_are_no_row_at_all() -> None:
    spin, _, config, before = real_round()
    assert "RJ-11" not in _by_id(mutate_ack(spin, _scatters(2)), config, before)


def test_a_bug_picture_named_after_a_line_comes_from_a_run_that_showed_it() -> None:
    bugs = json.loads((BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports/report_content.json").read_text(encoding="utf-8"))["bugs"]
    named = [(bug["id"], BASE / image) for bug in bugs for image in bug.get("images", []) if "press_see_" in image]
    assert named
    missing = []
    for bug, picture in named:
        line = picture.stem.split("press_see_", 1)[1]  # other characters were written as "_"
        pattern = ".{0,3}".join(map(re.escape, filter(None, line.split("_"))))
        shown = (picture.parents[1] / "aria_snapshot.txt").read_text(encoding="utf-8")
        if not re.search(pattern, shown, re.IGNORECASE):
            missing.append((bug, line))
    assert missing == []
