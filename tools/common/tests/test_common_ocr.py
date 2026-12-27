"""The text of a screenshot, read by code: what a tester would otherwise have to look at picture by picture."""

from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from common.ocr import main, picture_reader

pytest.importorskip("rapidocr")


def picture(path: Path, *lines: str) -> Path:
    image = Image.new("RGB", (760, 90 * len(lines)), "black")
    draw = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        draw.text((20, 18 + 90 * number), line, fill="white", font=ImageFont.load_default(size=44))
    image.save(path)
    return path


def test_the_lines_of_a_picture_are_read(tmp_path):
    lines = picture_reader()(picture(tmp_path / "shot.png", "BONUS BUY 25,000 USD", "8 FREESPINS"))

    assert any("25,000" in line for line in lines)
    assert any("FREESPINS" in line for line in lines)


def test_a_folder_is_read_picture_by_picture_and_find_keeps_only_matches(tmp_path, capsys):
    picture(tmp_path / "one.png", "WIN amount USD")
    picture(tmp_path / "two.png", "SPIN")

    assert main([str(tmp_path), "--find", "amount"]) == 0

    said = capsys.readouterr().out
    assert "one.png" in said and "amount" in said
    assert "two.png" not in said
    assert main([str(tmp_path / "two.png"), "--find", "NOPE"]) == 1


def test_a_picture_that_cannot_be_opened_is_said_and_fails(tmp_path, capsys):
    (tmp_path / "broken.png").write_text("x", encoding="utf-8")

    assert main([str(tmp_path)]) == 1
    assert "broken.png: not read" in capsys.readouterr().out


def test_nothing_to_read_is_a_usage_error(tmp_path, capsys):
    assert main([str(tmp_path)]) == 2
    assert main([]) == 2
