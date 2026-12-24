import json
from pathlib import Path

import pytest

from common.config import FIXTURE_PATH
from common.frames import ContractError, Frame, read_frames

MISSING = object()


def _line(**overrides: object) -> str:
    """One valid frame line; pass MISSING to drop a key."""
    base: dict[str, object] = {
        "seq": 0,
        "ts": None,
        "dir": "in",
        "url": "wss://h/socket.io/?EIO=4",
        "payload": "0{}",
    }
    base.update(overrides)
    return json.dumps({k: v for k, v in base.items() if v is not MISSING})


def _file(tmp_path: Path, lines: list[str], trailing_newline: bool = True) -> Path:
    path = tmp_path / "frames.jsonl"
    text = "\n".join(lines) + ("\n" if trailing_newline else "")
    path.write_text(text, encoding="utf-8", newline="")
    return path


def test_read_frames_accepts_the_real_fixture() -> None:
    frames = read_frames(FIXTURE_PATH)
    assert len(frames) == 53
    assert [f.seq for f in frames] == list(range(53))
    assert all(isinstance(f, Frame) for f in frames)
    assert frames[0].ts is None
    assert frames[0].payload.startswith("0{")


def test_read_frames_accepts_optional_fields(tmp_path: Path) -> None:
    path = _file(
        tmp_path,
        [
            _line(seq=0, ts="2026-12-21T14:18:00.123Z", binary=True),
            _line(seq=1, altered=True, note="tamper: bet 0.5 -> 99"),
            _line(seq=2, ts=MISSING),
        ],
    )
    frames = read_frames(path)
    assert frames[0].binary is True and frames[0].ts == "2026-12-21T14:18:00.123Z"
    assert frames[1].altered is True and frames[1].note == "tamper: bet 0.5 -> 99"
    assert frames[2].ts is None and frames[2].altered is False


def test_read_frames_rejects_unknown_dir(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="dir"):
        read_frames(_file(tmp_path, [_line(dir="sideways")]))


def test_read_frames_rejects_missing_seq(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="seq"):
        read_frames(_file(tmp_path, [_line(seq=MISSING)]))


def test_read_frames_rejects_duplicate_seq(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="duplicate"):
        read_frames(_file(tmp_path, [_line(seq=0), _line(seq=0)]))


def test_read_frames_rejects_out_of_order_seq(tmp_path: Path) -> None:
    lines = [_line(seq=0), _line(seq=1), _line(seq=2), _line(seq=1)]
    with pytest.raises(ContractError, match="out of order"):
        read_frames(_file(tmp_path, lines))


def test_read_frames_reports_a_gap_in_seq(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="gap"):
        read_frames(_file(tmp_path, [_line(seq=0), _line(seq=2)]))


def test_read_frames_rejects_a_first_seq_other_than_zero(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="first seq"):
        read_frames(_file(tmp_path, [_line(seq=5)]))


def test_read_frames_rejects_altered_without_note(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="note"):
        read_frames(_file(tmp_path, [_line(altered=True)]))


def test_read_frames_rejects_altered_with_empty_note(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="note"):
        read_frames(_file(tmp_path, [_line(altered=True, note="")]))


def test_read_frames_rejects_half_written_last_line(tmp_path: Path) -> None:
    lines = [_line(seq=0), _line(seq=1)[:-12]]
    with pytest.raises(ContractError, match="line 2"):
        read_frames(_file(tmp_path, lines, trailing_newline=False))


def test_read_frames_rejects_empty_file(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="empty"):
        read_frames(_file(tmp_path, [], trailing_newline=False))


def test_read_frames_rejects_a_blank_line_in_the_middle(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="line 2"):
        read_frames(_file(tmp_path, [_line(seq=0), "", _line(seq=1)]))


@pytest.mark.parametrize(
    "overrides, fragment",
    [
        ({"seq": "0"}, "seq"),
        ({"seq": True}, "seq"),
        ({"seq": -1}, "seq"),
        ({"ts": 5}, "ts"),
        ({"payload": 12}, "payload"),
        ({"url": None}, "url"),
        ({"binary": "yes"}, "binary"),
        ({"unknown_field": 1}, "unknown_field"),
    ],
)
def test_read_frames_rejects_wrong_types_and_unknown_fields(
    tmp_path: Path, overrides: dict[str, object], fragment: str
) -> None:
    with pytest.raises(ContractError, match=fragment):
        read_frames(_file(tmp_path, [_line(**overrides)]))


def test_read_frames_rejects_a_line_that_is_not_an_object(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="line 1"):
        read_frames(_file(tmp_path, ["[1, 2, 3]"]))


def test_read_frames_accepts_crlf_line_endings(tmp_path: Path) -> None:
    path = tmp_path / "crlf.jsonl"
    path.write_bytes((_line(seq=0) + "\r\n" + _line(seq=1) + "\r\n").encode("utf-8"))
    assert [f.seq for f in read_frames(path)] == [0, 1]


def test_read_frames_keeps_unicode_line_separators_inside_a_payload(tmp_path: Path) -> None:
    payload = "42[\"x\u2028y\"]"
    path = _file(tmp_path, [_line(seq=0, payload=payload)])
    assert read_frames(path)[0].payload == payload


def test_a_frames_file_saved_with_a_bom_is_read(tmp_path: Path) -> None:
    """Reviewer D7: PowerShell and some editors add one."""
    copy = tmp_path / "frames.jsonl"
    copy.write_bytes(b"\xef\xbb\xbf" + FIXTURE_PATH.read_bytes())

    assert len(read_frames(copy)) == len(read_frames(FIXTURE_PATH))
