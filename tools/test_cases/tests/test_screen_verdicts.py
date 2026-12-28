"""F02 Task 6: a verdict read from a screen counts only next to its picture."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import screen_verdicts  # noqa: E402

HEAD = "slot,check,case_key,bug,status,fact,picture\n"


def _write(tmp_path: Path, rows: str, picture: bytes | None = b"png") -> Path:
    folder = tmp_path / "tools/testdata/testing" / "test_cases"
    (folder / "pictures").mkdir(parents=True)
    if picture is not None:
        (folder / "pictures" / "a.png").write_bytes(picture)
    (folder / "screen_verdicts.csv").write_text(HEAD + rows, encoding="utf-8-sig")
    return tmp_path


ROW = "slot_milk,money_format,,BUG-10,fail,two formats on one screen,tools/testdata/testing/test_cases/pictures/a.png\n"


def test_a_verdict_with_its_picture_is_read(tmp_path) -> None:
    [verdict] = screen_verdicts.load(_write(tmp_path, ROW))

    assert (verdict.slot, verdict.check, verdict.bug, verdict.status) == ("slot_milk", "money_format", "BUG-10", "fail")
    assert verdict.picture.endswith("a.png")


def test_where_no_evidence_picture_was_shipped_the_verdicts_are_still_read(tmp_path) -> None:
    (tmp_path / "tools/testdata/deployment/report/evidence/slot_milk").mkdir(parents=True)

    [verdict] = screen_verdicts.load(_write(tmp_path, ROW, None))

    assert verdict.bug == "BUG-10"


def test_one_missing_picture_among_shipped_ones_is_still_refused(tmp_path) -> None:
    folder = tmp_path / "tools/testdata/deployment/report/evidence/slot_milk/run"
    folder.mkdir(parents=True)
    (folder / "other.png").write_bytes(b"png")

    with pytest.raises(ValueError, match="row 2.*picture"):
        screen_verdicts.load(_write(tmp_path, ROW, None))


def test_no_file_is_no_verdict(tmp_path) -> None:
    assert screen_verdicts.load(tmp_path) == []


@pytest.mark.parametrize(("row", "picture", "why"), [
    (ROW, None, "picture"),
    (ROW, b"", "picture"),
    (ROW.replace(",fail,", ",maybe,"), b"png", "status"),
    (ROW.replace("slot_milk", "slot_nope"), b"png", "slot"),
    (ROW.replace("tools/testdata/testing/test_cases/pictures/a.png", ""), b"png", "picture"),
])
def test_a_verdict_that_cannot_be_trusted_is_refused_and_named(tmp_path, row, picture, why) -> None:
    with pytest.raises(ValueError, match=rf"row 2.*{why}"):
        screen_verdicts.load(_write(tmp_path, row, picture))
