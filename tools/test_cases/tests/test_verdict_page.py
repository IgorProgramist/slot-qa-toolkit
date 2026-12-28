"""F03 tool 5: the pictures of one check side by side; a click per slot, a CSV back into screen_verdicts.csv."""

import csv
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matrix_verdicts  # noqa: E402
import screen_verdicts  # noqa: E402
import verdict_page  # noqa: E402

PICTURES = Path("tools/testdata/testing") / "test_cases" / "pictures"


def _picture(base: Path, name: str) -> Path:
    (base / PICTURES).mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 4)).save(base / PICTURES / name)
    return base / PICTURES / name


def test_a_card_per_picture_with_its_slot_and_a_choice(tmp_path) -> None:
    _picture(tmp_path, "slot_milk_money.png")
    _picture(tmp_path, "slot_glifo_money.png")
    _picture(tmp_path, "slot_milk_sound_window.png")

    page = verdict_page.build("money", "money_format", "BUG-10", ["slot_milk", "slot_glifo", "slot_joker_777"], tmp_path)

    assert page.count('class="card"') == 2 and page.count("data:image/") == 2
    assert 'data-picture="tools/testdata/testing/test_cases/pictures/slot_milk_money.png"' in page
    assert 'data-check="money_format"' in page and 'data-bug="BUG-10"' in page


def test_no_picture_of_the_check_is_an_error_not_an_empty_page(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        verdict_page.build("money", "money_format", "BUG-10", ["slot_milk"], tmp_path)


def _answers(path: Path, rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(screen_verdicts.Verdict.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _row(**changes) -> dict:
    row = {"slot": "slot_milk", "check": "money_format", "case_key": "", "bug": "BUG-10", "status": "fail",
           "fact": "0.5 поруч з 0.10", "picture": (PICTURES / "slot_milk_money.png").as_posix()}
    return row | changes


@pytest.mark.parametrize("bad", [{"status": "maybe"}, {"fact": " "}, {"picture": "none.png"}])
def test_a_bad_answer_writes_nothing(tmp_path, bad) -> None:
    _picture(tmp_path, "slot_milk_money.png")

    with pytest.raises(ValueError):
        verdict_page.take(_answers(tmp_path / "a.csv", [_row(), _row(**bad)]), tmp_path)

    assert not (tmp_path / screen_verdicts.FILE).exists()


def test_good_answers_land_in_the_verdict_file(tmp_path) -> None:
    _picture(tmp_path, "slot_milk_money.png")

    assert verdict_page.take(_answers(tmp_path / "a.csv", [_row()]), tmp_path) == 1

    [row] = list(csv.DictReader((tmp_path / screen_verdicts.FILE).open(encoding="utf-8-sig", newline="")))
    assert row["status"] == "fail" and row["slot"] == "slot_milk"


@pytest.mark.parametrize("bad", [{"slot": "slot_nope"}, {"check": ""}, {"bug": ""}])
def test_an_answer_the_reader_would_refuse_is_refused_when_written(tmp_path, bad) -> None:
    _picture(tmp_path, "slot_milk_money.png")

    with pytest.raises(ValueError):
        verdict_page.take(_answers(tmp_path / "a.csv", [_row(**bad)]), tmp_path)

    assert not (tmp_path / screen_verdicts.FILE).exists()


def test_a_row_with_an_extra_column_leaves_the_file_as_it_was(tmp_path) -> None:
    out = tmp_path / screen_verdicts.FILE
    matrix_verdicts.write([_row()], out)
    before = out.read_bytes()

    with pytest.raises(ValueError):
        matrix_verdicts.write([_row() | {"extra": "x"}], out)

    assert out.read_bytes() == before
