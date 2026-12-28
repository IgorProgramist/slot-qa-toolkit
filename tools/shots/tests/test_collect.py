"""F08 T3: the walks' pictures in the layout of the package: by game and window, by language and game, two kinds of collage."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from shots import collect as c

needs_ffmpeg = pytest.mark.skipif(shutil.which(c.FFMPEG) is None, reason="ffmpeg is not on PATH")


def _png(path: Path, seed: int, size: tuple[int, int] = (320, 180)) -> Path:
    """A picture that is clearly different for another seed, and hardly for the same seed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", size, "black")
    draw = ImageDraw.Draw(image)
    for k in range(8):
        x, y = (seed * 37 + k * 53) % (size[0] - 40), (seed * 91 + k * 29) % (size[1] - 30)
        draw.rectangle([x, y, x + 40, y + 30], fill=((seed * 50) % 256, (k * 40) % 256, 200))
    image.save(path)
    return path


def _cell(folder: Path, shots: list[tuple[str, int]], absent=()) -> None:
    states = []
    for at, (state, seed) in enumerate(shots, 1):
        _png(folder / f"{at:02d}.png", seed)
        states.append({"file": f"{at:02d}.png", "state": state})
    (folder / "states.json").write_text(json.dumps({"states": states, "absent": list(absent), "short": ""}), encoding="utf-8")


def _raw(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    _cell(raw / "games" / "slot_milk" / "16x9", [("main", 1), ("menu", 2), ("store", 3), ("paytable_top", 4)])
    _cell(raw / "games" / "slot_joker_coin2" / "16x9", [("main", 5), ("paytable_top", 6)], absent=["store"])
    _cell(raw / "games" / "slot_milk" / "mobile", [("main", 7), ("main_sideways", 8), ("menu", 7)])
    for at, lang in enumerate(("en", "es")):
        _cell(raw / "languages" / lang / "slot_milk", [("main", 10 + at), ("paytable_top", 20 + at)])
    return raw


def _files(out: Path) -> set[str]:
    return {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}


@needs_ffmpeg
def test_the_layout_and_the_names_of_the_games(tmp_path) -> None:
    c.collect(_raw(tmp_path), tmp_path / "out")

    files = _files(tmp_path / "out")
    assert {"games/milk_runners/16x9/01.jpg", "games/joker_coin_extra_row/16x9/02.jpg", "games/milk_runners/mobile/02_sideways.jpg",
            "languages/by-language/es/milk_runners/01.jpg", "languages/collages/games/milk_runners.jpg",
            "languages/collages/features/store.jpg", "languages/collages/features/paytable.jpg", "manifest.json"} <= files
    assert not [f for f in files if "slot_" in f or f.endswith((".png", ".html")) or "approx" in f]


@needs_ffmpeg
def test_the_same_screen_twice_in_one_folder_is_kept_once_and_a_short_folder_is_said(tmp_path) -> None:
    c.collect(_raw(tmp_path), tmp_path / "out")

    mobile = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))["folders"]["games/milk_runners/mobile"]
    assert mobile["count"] == 2 and mobile["why"]  # the third picture is the first one again; fewer than 10 is said


@needs_ffmpeg
def test_a_feature_collage_names_the_games_that_lack_it(tmp_path) -> None:
    c.collect(_raw(tmp_path), tmp_path / "out")

    features = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))["features"]
    assert features["store"]["games"] == ["milk_runners"] and features["store"]["lacks"] == ["joker_coin_extra_row"]


@needs_ffmpeg
def test_a_picture_that_asks_to_turn_the_screen_is_refused(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(c, "read_text", lambda path: "Rotate your device" if path.name == "02.png" and "mobile" in str(path) else "")

    c.collect(_raw(tmp_path), tmp_path / "out")

    assert not (tmp_path / "out" / "games" / "milk_runners" / "mobile" / "02_sideways.jpg").exists()


def test_no_pictures_is_an_error_not_an_empty_folder(tmp_path, capsys) -> None:
    assert c.main(["--raw", str(tmp_path / "w"), "--out", str(tmp_path / "o")]) == 2
    assert not (tmp_path / "o").exists() and "no pictures" in capsys.readouterr().err


def _dialog(path: Path, words: int) -> None:
    """A small dialog over the same dimmed game: the two screens differ in a few lines of text only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (320, 180), (30, 30, 30))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, 159, 179], fill=(120, 90, 60))
    draw.rectangle([100, 30, 220, 150], fill=(20, 20, 24))
    for k in range(words):
        draw.rectangle([110, 40 + 14 * k, 180, 43 + 14 * k], fill=(120, 120, 120))  # thin grey text
    image.save(path)


@needs_ffmpeg
def test_two_screens_that_differ_only_inside_a_dialog_are_both_kept(tmp_path) -> None:
    cell = tmp_path / "raw" / "games" / "slot_milk" / "16x9"
    _dialog(cell / "01.png", 2)
    _dialog(cell / "02.png", 4)
    _dialog(cell / "03.png", 4)
    states = [{"file": "01.png", "state": "menu"}, {"file": "02.png", "state": "paytable_top"}, {"file": "03.png", "state": "paytable_top"}]
    (cell / "states.json").write_text(json.dumps({"states": states}), encoding="utf-8")

    assert c.collect(tmp_path / "raw", tmp_path / "out") == 2  # the repeat of one state goes, the other state stays


@needs_ffmpeg
def test_a_game_without_a_walk_at_16x9_is_named_as_lacking(tmp_path) -> None:
    raw = _raw(tmp_path)
    _cell(raw / "games" / "slot_glifo" / "mobile", [("main", 30)])

    c.collect(raw, tmp_path / "out")

    features = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))["features"]
    assert "glifo_ways" in features["store"]["lacks"]


@needs_ffmpeg
def test_a_picture_of_an_earlier_run_does_not_stay_in_the_package(tmp_path) -> None:
    stale = tmp_path / "out" / "games" / "slot_old" / "16x9" / "01.jpg"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")

    c.collect(_raw(tmp_path), tmp_path / "out")

    assert not stale.exists()


@needs_ffmpeg
def test_the_bought_bonuses_make_their_own_collage_from_the_recorded_videos(tmp_path) -> None:
    import subprocess

    raw = _raw(tmp_path)
    video = raw / "features" / "videos" / "slot_milk_2026-12-28_buy_standard" / "page.webm"
    video.parent.mkdir(parents=True)
    # 3 s of red, then 1 s of blue: the frame at three quarters of the way is past the store and in the bonus
    subprocess.run([c.FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=320x180:d=2.8", "-f", "lavfi", "-i",
                    "color=blue:s=320x180:d=1.2", "-filter_complex", "[0][1]concat=n=2:v=1[v]", "-map", "[v]", str(video)], check=True)

    c.collect(raw, tmp_path / "out")

    features = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))["features"]
    assert features["bonus"]["games"] == ["milk_runners"] and features["bonus"]["lacks"] == ["joker_coin_extra_row"]
    with Image.open(tmp_path / "out" / "languages" / "collages" / "features" / "bonus.jpg") as sheet:
        red, _, blue = sheet.convert("RGB").getpixel((200, 120))
    assert blue > 200 and red < 80
