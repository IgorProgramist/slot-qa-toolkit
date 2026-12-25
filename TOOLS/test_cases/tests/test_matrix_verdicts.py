"""F02 Task 6: the sound window verdict of each slot comes from its window matrix, with a picture."""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matrix_verdicts  # noqa: E402
import screen_verdicts  # noqa: E402

KEY = "layout|REL-10.2|812x375"


def _matrix(root: Path, slot: str, hidden: tuple[str, ...] = (), picture: bool = True) -> None:
    folder = root / slot / "matrix"
    folder.mkdir(parents=True)
    with (folder / "matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("size", "frame", "button", "top", "bottom", "on_screen"))
        for size in ("desktop", "phone_landscape", "desktop_short"):
            for button in ("No", "Yes"):
                writer.writerow((size, "1x1", button, 0, 0, "false" if size in hidden else "true"))
    if picture:
        (folder / "phone_landscape.png").write_bytes(b"png")


def test_a_hidden_button_fails_the_slot_and_names_the_sizes_with_a_copied_picture(tmp_path) -> None:
    _matrix(tmp_path / "runs", "slot_a", hidden=("phone_landscape", "desktop_short"))

    [row] = matrix_verdicts.verdicts(tmp_path / "runs", tmp_path, {"slot_a": KEY})

    assert (row["slot"], row["check"], row["bug"], row["status"], row["case_key"]) == ("slot_a", "sound_window", "BUG-07", "fail", KEY)
    assert row["fact"] == "кнопки вікна звуку за екраном: desktop_short, phone_landscape; саме 812×375 окремо не міряли"
    assert (tmp_path / row["picture"]).read_bytes() == b"png"


def test_the_size_of_the_case_is_not_said_to_be_unmeasured_once_it_was_measured(tmp_path) -> None:
    _matrix(tmp_path / "runs", "slot_a", hidden=("phone_812x375",))
    with (tmp_path / "runs" / "slot_a" / "matrix" / "matrix.csv").open("a", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerow(("phone_812x375", "1x1", "No", 0, 0, "false"))
    [row] = matrix_verdicts.verdicts(tmp_path / "runs", tmp_path, {"slot_a": KEY})
    assert row["status"] == "fail" and "не міряли" not in row["fact"]


def test_a_slot_with_every_button_on_screen_passes_with_the_count_of_sizes(tmp_path) -> None:
    _matrix(tmp_path / "runs", "slot_a")

    [row] = matrix_verdicts.verdicts(tmp_path / "runs", tmp_path, {"slot_a": KEY})

    assert row["status"] == "pass" and row["fact"] == "кнопки вікна звуку на екрані на 3 розмірах із 3"


def test_no_matrix_no_picture_or_no_row_gives_no_verdict_never_a_pass(tmp_path) -> None:
    _matrix(tmp_path / "runs", "slot_a", picture=False)
    empty = tmp_path / "runs" / "slot_c" / "matrix"
    empty.mkdir(parents=True)
    (empty / "matrix.csv").write_text("size,frame,button,top,bottom,on_screen\n", encoding="utf-8")
    (empty / "phone_landscape.png").write_bytes(b"png")

    assert matrix_verdicts.verdicts(tmp_path / "runs", tmp_path, {"slot_a": KEY, "slot_b": KEY, "slot_c": KEY}) == []


def test_writing_keeps_the_rows_of_other_checks_and_replaces_its_own(tmp_path) -> None:
    _matrix(tmp_path / "runs", "slot_a", hidden=("desktop_short",))
    other = {"slot": "slot_a", "check": "money_format", "case_key": "k", "bug": "BUG-10", "status": "fail",
             "fact": "f", "picture": "p.png"}
    old = {**other, "check": "sound_window", "status": "pass"}
    out = tmp_path / screen_verdicts.FILE
    matrix_verdicts.write([other, old], out)

    matrix_verdicts.write(matrix_verdicts.verdicts(tmp_path / "runs", tmp_path, {"slot_a": KEY}), out)

    with out.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [(r["check"], r["status"]) for r in rows] == [("money_format", "fail"), ("sound_window", "fail")]
