import shutil
import subprocess
from pathlib import Path

import pytest

from video_shrink import duration, main, shrink

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not on PATH")


def clip(path: Path, seconds: int = 2, size: str = "1280x800", bitrate: str = "4M") -> Path:
    """A real, deliberately heavy screen-like recording made by ffmpeg itself."""
    path.parent.mkdir(parents=True, exist_ok=True)
    codec = ["-c:v", "libvpx", "-b:v", bitrate, "-crf", "4"] if path.suffix == ".webm" else ["-c:v", "libx264", "-b:v", bitrate]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25", "-t", str(seconds),
                    *codec, str(path)], check=True)
    return path


def size_of(path: Path) -> str:
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_a_recording_becomes_a_smaller_mp4_of_the_same_length_and_the_source_stays(tmp_path):
    source = clip(tmp_path / "bonus.webm")
    before = source.read_bytes()

    result = shrink(source)

    assert result.status == "shrunk" and result.target == tmp_path / "bonus_small.mp4"
    assert result.target.stat().st_size < len(before) and source.read_bytes() == before
    assert abs(duration(result.target) - duration(source)) < 0.2 and size_of(result.target) == "1152,720"


def test_a_small_picture_is_not_enlarged(tmp_path):
    result = shrink(clip(tmp_path / "phone.webm", size="390x844"), height=1000)

    assert size_of(result.target) == "390,844"


def test_an_odd_width_is_rounded_so_the_player_accepts_it(tmp_path):
    result = shrink(clip(tmp_path / "odd.webm", size="1488x874"))

    assert int(size_of(result.target).split(",")[0]) % 2 == 0


def test_a_video_that_would_grow_is_left_alone_and_no_copy_stays(tmp_path):
    source = clip(tmp_path / "tiny.mp4", size="320x240", bitrate="30k")

    result = shrink(source, crf=1)

    assert result.status == "kept" and not (tmp_path / "tiny_small.mp4").exists()


def test_an_earlier_copy_is_not_overwritten(tmp_path):
    source = clip(tmp_path / "a.webm")
    (tmp_path / "a_small.mp4").write_bytes(b"keep me")

    assert shrink(source).status == "exists" and (tmp_path / "a_small.mp4").read_bytes() == b"keep me"


def test_a_broken_file_is_a_failure_with_the_reason_and_leaves_nothing(tmp_path):
    source = tmp_path / "broken.webm"
    source.write_bytes(b"not a video")

    result = shrink(source)

    assert result.status == "failed" and result.reason and not (tmp_path / "broken_small.mp4").exists()


def test_two_videos_that_differ_only_by_extension_both_get_a_copy(tmp_path, capsys):
    clip(tmp_path / "a.webm")
    clip(tmp_path / "a.mp4")

    assert main([str(tmp_path)]) == 0

    assert sorted(p.name for p in tmp_path.glob("*_small.mp4")) == ["a_mp4_small.mp4", "a_webm_small.mp4"]


def test_the_command_takes_a_folder_skips_its_own_copies_and_reports_each_file(tmp_path, capsys):
    clip(tmp_path / "one" / "a.webm")
    clip(tmp_path / "two" / "b.webm")

    assert main([str(tmp_path)]) == 0
    assert main([str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert out.count("shrunk") == 2 and out.count("exists") == 2 and "a_small_small" not in out


def test_the_command_fails_when_a_file_fails_and_refuses_an_empty_place(tmp_path, capsys):
    (tmp_path / "bad.webm").write_bytes(b"x")
    assert main([str(tmp_path)]) == 1
    assert main([str(tmp_path / "nothing")]) == 2
    assert "no video" in capsys.readouterr().err


def test_a_file_that_happens_to_carry_the_scratch_name_is_not_touched(tmp_path):
    source = clip(tmp_path / "a.webm")
    other = tmp_path / "a_small.part.mp4"
    other.write_bytes(b"someone's own file")

    assert shrink(source).status == "shrunk" and other.read_bytes() == b"someone's own file"
