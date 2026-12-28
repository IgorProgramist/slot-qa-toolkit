"""No check may say pass when there is nothing to judge: no run, an empty capture, a broken capture, English texts only."""

import importlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import kit  # noqa: E402

CHECKS = sorted(p.stem for p in Path(__file__).resolve().parents[1].glob("check_*.py"))


def _slot(tmp_path: Path, frames: str | None, english_only: bool = False) -> kit.Slot:
    if frames is not None:
        run = tmp_path / "tools/testdata/deployment" / "report" / "evidence" / "slot_x" / "2026-12-22_live"
        run.mkdir(parents=True)
        (run / "frames.jsonl").write_text(frames, encoding="utf-8")
    if english_only:
        lang = tmp_path / "tools/testdata/testing" / "real_samples" / "lang" / "slot_x"
        lang.mkdir(parents=True)
        (lang / "lang_en.json").write_text(json.dumps({"A": "Pays from 3. Not gambled."}), encoding="utf-8")
    return kit.Slot("slot_x", tmp_path)


@pytest.mark.parametrize("name", CHECKS)
@pytest.mark.parametrize("case", ["no run", "empty capture", "broken capture", "english only"])
def test_nothing_to_judge_is_never_a_pass(name: str, case: str, tmp_path: Path) -> None:
    frames = {"no run": None, "empty capture": "", "broken capture": "not a frame\n", "english only": None}[case]
    check = importlib.import_module(name).check

    result = kit.safe(check, _slot(tmp_path, frames, english_only=case == "english only"))

    assert result.status != "pass", result.fact
