from pathlib import Path

from PIL import Image

from screen_sheet import build, main, natural_order


def shot(path: Path, colour: str, size: tuple[int, int] = (400, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def test_the_help_text_names_no_file_outside_this_tool():
    import screen_sheet

    assert "AI/tools" not in screen_sheet.__doc__ and "contact_sheet.py" not in screen_sheet.__doc__


def test_spin_10_comes_after_spin_2():
    names = [Path(n) for n in ("spin_10.png", "spin_2.png", "press_Buy.png", "spin_1.png")]

    assert [p.name for p in natural_order(names)] == ["press_Buy.png", "spin_1.png", "spin_2.png", "spin_10.png"]


def test_the_sheet_holds_every_picture_in_its_cell_without_stretching_it(tmp_path):
    files = [shot(tmp_path / f"spin_{i}.png", colour) for i, colour in enumerate(("red", "lime", "blue"), 1)]
    files.append(shot(tmp_path / "tall.png", "white", size=(200, 200)))

    out = build(files, tmp_path / "sheet.png", cols=2, cell=100)

    with Image.open(out) as sheet:
        width, height = sheet.size
        assert width == 200 and height > 200  # two rows of 100 plus a line of text under each
        row = height // 2
        assert sheet.getpixel((50, 50)) == (255, 0, 0) and sheet.getpixel((150, 50)) == (0, 255, 0)
        assert sheet.getpixel((50, row + 50)) == (0, 0, 255)
        assert sheet.getpixel((50, 5)) != (255, 0, 0)  # a 2:1 picture keeps its shape, so the cell has a margin


def test_the_command_takes_a_folder_and_does_not_put_an_older_sheet_on_the_sheet(tmp_path, capsys):
    shot(tmp_path / "a.png", "red")
    shot(tmp_path / "b.jpg", "lime")

    assert main([str(tmp_path), "--cols", "4", "--cell", "100"]) == 0

    out = tmp_path / "contact_sheet.png"
    assert out.exists() and "2 pictures" in capsys.readouterr().out
    with Image.open(out) as sheet:
        assert sheet.size[0] == 400


def test_an_existing_sheet_is_not_overwritten_and_an_empty_folder_is_an_error(tmp_path, capsys):
    shot(tmp_path / "a.png", "red")
    (tmp_path / "out.png").write_bytes(b"keep")

    assert main([str(tmp_path), "--out", str(tmp_path / "out.png")]) == 2 and (tmp_path / "out.png").read_bytes() == b"keep"
    assert main([str(tmp_path / "none")]) == 2
    assert "exists" in capsys.readouterr().err


def test_wide_screenshots_do_not_leave_empty_bands_between_the_rows(tmp_path):
    files = [shot(tmp_path / f"s{i}.png", "red", size=(1488, 874)) for i in range(2)]

    with Image.open(build(files, tmp_path / "sheet.png", cols=2, cell=200)) as sheet:
        assert sheet.size[0] == 400 and 118 <= sheet.size[1] <= 140  # 117 px of picture and one line of text
