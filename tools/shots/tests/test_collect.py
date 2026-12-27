"""F07 T8: one folder of screenshots by game, ratio and language, small JPEGs, the same picture once."""

from pathlib import Path

from PIL import Image

from shots.collect import collect, folder_of, main


def _png(path: Path, size: tuple[int, int], color: str = "red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def _sources(tmp_path: Path) -> tuple[Path, Path]:
    walk, ratios = tmp_path / "walk", tmp_path / "ratios"
    _png(walk / "screens_slot_milk_en" / "main.png", (412, 839), "red")
    _png(walk / "screens_slot_milk_he" / "main.png", (412, 839), "blue")
    _png(ratios / "slot_milk_desktop" / "game_desktop_1024x768.png", (1024, 768))
    _png(ratios / "slot_milk_phone" / "game_phone_1024x768.png", (1024, 768))  # the same bytes: kept once
    _png(ratios / "slot_milk_phone" / "game_phone_768x1024.png", (768, 1024), "green")
    return walk, ratios


def test_a_folder_name_says_the_ratio_without_signs_a_path_refuses() -> None:
    assert folder_of(1024, 768) == "4x3" and folder_of(412, 839) == "approx_9x18"


def test_games_and_languages_get_their_own_folders(tmp_path: Path) -> None:
    walk, ratios = _sources(tmp_path)

    collect(walk, ratios, tmp_path / "screenshots")

    names = sorted(p.relative_to(tmp_path / "screenshots").as_posix() for p in (tmp_path / "screenshots").rglob("*") if p.is_file())
    assert names == [
        "games/slot_milk/3x4/slot_milk_3x4_en_768x1024_touch.jpg",
        "games/slot_milk/4x3/slot_milk_4x3_en_1024x768_desktop.jpg",
        "index.html",
        "languages/by-language/en/approx_9x18/slot_milk_approx_9x18_en_412x839.jpg",
        "languages/by-language/he/approx_9x18/slot_milk_approx_9x18_he_412x839.jpg",
        "languages/collages/approx_9x18/412x839-slot_milk.jpg",
    ]


def test_the_collage_holds_every_language_side_by_side(tmp_path: Path) -> None:
    walk, ratios = _sources(tmp_path)

    collect(walk, ratios, tmp_path / "out")

    with Image.open(tmp_path / "out/languages/collages/approx_9x18/412x839-slot_milk.jpg") as collage:
        assert collage.width == 2 * 412 and collage.height > 839  # two tiles, with a line that names each language


def test_the_index_links_every_picture(tmp_path: Path) -> None:
    walk, ratios = _sources(tmp_path)

    collect(walk, ratios, tmp_path / "out")

    page = (tmp_path / "out/index.html").read_text(encoding="utf-8")
    for path in (tmp_path / "out").rglob("*.jpg"):
        assert f'href="{path.relative_to(tmp_path / "out").as_posix()}"' in page, path


def test_no_pictures_is_an_error_not_an_empty_folder(tmp_path: Path, capsys) -> None:
    assert main(["--walk", str(tmp_path / "w"), "--ratios", str(tmp_path / "r"), "--out", str(tmp_path / "o")]) == 2
    assert not (tmp_path / "o").exists() and "no pictures" in capsys.readouterr().err


def test_a_language_whose_picture_is_the_same_bytes_keeps_its_own_file(tmp_path: Path) -> None:
    walk, ratios = _sources(tmp_path)
    _png(walk / "screens_slot_milk_ru" / "main.png", (412, 839), "red")  # the bytes of the English one

    collect(walk, ratios, tmp_path / "out")

    assert (tmp_path / "out/languages/by-language/ru/approx_9x18/slot_milk_approx_9x18_ru_412x839.jpg").is_file()
    with Image.open(tmp_path / "out/languages/collages/approx_9x18/412x839-slot_milk.jpg") as collage:
        assert collage.width == 3 * 412
