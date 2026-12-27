import hashlib
import struct
import zlib
from pathlib import Path

from PIL import Image

from png_optimize import main, optimize


def picture(path: Path, mode: str = "RGBA") -> Path:
    """A PNG saved wastefully (no compression), as some writers do."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new(mode, (200, 120))
    for x in range(200):
        for y in range(120):
            value = (x * 7 + y) % 256
            image.putpixel((x, y), (value, x % 256, y % 256, 200) if mode == "RGBA" else (value, x % 256, y % 256))
    image.save(path, compress_level=0)
    return path


def pixels(path: Path) -> tuple[str, bytes]:
    with Image.open(path) as image:
        return image.mode, image.tobytes()


def test_without_loss_the_file_gets_smaller_and_every_pixel_stays(tmp_path):
    path = picture(tmp_path / "shot.png")
    before, size = pixels(path), path.stat().st_size

    result = optimize(path)

    assert result.status == "optimized" and path.stat().st_size < size and pixels(path) == before


def test_a_file_that_cannot_get_smaller_is_not_touched(tmp_path):
    path = picture(tmp_path / "shot.png")
    optimize(path)
    bytes_after = path.read_bytes()

    assert optimize(path).status == "kept" and path.read_bytes() == bytes_after


def test_a_png_a_report_is_bound_to_by_its_hash_keeps_its_bytes(tmp_path):
    path = picture(tmp_path / "run" / "screenshots" / "shot.png")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (tmp_path / "run" / "report.html").write_text(f"<td>shot.png</td><td>{digest}</td>", encoding="utf-8")
    before = path.read_bytes()

    result = optimize(path)

    assert result.status == "bound" and path.read_bytes() == before


def test_the_lossy_way_writes_a_copy_with_few_colours_and_never_touches_the_original(tmp_path):
    path = picture(tmp_path / "shot.png", mode="RGB")
    before = path.read_bytes()

    result = optimize(path, colors=16)

    assert result.status == "optimized" and result.target == tmp_path / "shot_small.png" and path.read_bytes() == before
    with Image.open(result.target) as copy:
        assert copy.mode == "P" and len(copy.getcolors(256)) <= 16 and copy.size == (200, 120)


def test_an_animated_png_is_left_alone(tmp_path):
    path = tmp_path / "anim.png"
    frames = [Image.new("RGBA", (10, 10), colour) for colour in ("red", "blue")]
    frames[0].save(path, save_all=True, append_images=frames[1:], compress_level=0)
    before = path.read_bytes()

    assert optimize(path).status == "kept" and path.read_bytes() == before


def test_a_broken_png_is_a_failure(tmp_path):
    path = tmp_path / "bad.png"
    path.write_bytes(b"\x89PNG broken")

    result = optimize(path)

    assert result.status == "failed" and result.reason


def test_the_command_walks_a_folder_and_sums_the_gain(tmp_path, capsys):
    picture(tmp_path / "a.png")
    picture(tmp_path / "deep" / "b.png")

    assert main([str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert "total: 2 files" in out and "KB ->" in out


def test_the_command_refuses_a_place_with_no_png(tmp_path, capsys):
    assert main([str(tmp_path)]) == 2
    assert "no png" in capsys.readouterr().err


def test_a_16_bit_picture_is_left_alone_because_rewriting_it_would_lose_half_of_it(tmp_path):
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + struct.pack(">6H", 1, 257, 513, 769, 1025, 1281) for _ in range(2))
    path = tmp_path / "deep.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 16, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows, 0)) + chunk(b"IEND", b""))
    before = path.read_bytes()

    assert optimize(path).status == "kept" and path.read_bytes() == before


def test_a_write_that_fails_leaves_the_picture_as_it_was(tmp_path, monkeypatch):
    import png_optimize

    path = picture(tmp_path / "shot.png")
    before = path.read_bytes()

    def full_disk(source, target):
        raise OSError(28, "no space left")

    monkeypatch.setattr(png_optimize.os, "replace", full_disk)

    assert optimize(path).status == "failed" and path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["shot.png"]


def test_the_lossy_copy_keeps_what_was_see_through(tmp_path):
    path = tmp_path / "overlay.png"
    picture(path)
    with Image.open(path) as source:
        image = source.copy()
    image.putalpha(Image.linear_gradient("L").resize(image.size))
    image.save(path, compress_level=0)

    result = optimize(path, colors=32)

    with Image.open(result.target) as copy:
        alpha = copy.convert("RGBA").getchannel("A")
    assert result.status == "optimized" and alpha.getextrema()[0] < 40 and alpha.getextrema()[1] > 200
