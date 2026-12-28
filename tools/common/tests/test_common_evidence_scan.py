"""EVS1: the fail-closed secret check of an evidence folder; it names file, line and kind, never the value."""

from pathlib import Path

import pytest

from common.evidence_scan import EmptyEvidenceError, main, scan_folder

HEX64 = "0123456789abcdef" * 4
ULID = "01JZ8Q4S9T7V2W3X4Y5Z6A7B8C"
WORKLOG = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    "line",
    [
        '{"session":"' + HEX64 + '"}',
        '{\\"sessionId\\":\\"' + ULID + '\\"}',
        "wss://h/s?session=" + HEX64,
        "return_url=https%3A%2F%2Fx%3Flobby_session%3D" + ULID,
        "lobby_session: " + ULID,
        '{"authToken":"abc"}',
        '{"uuid":"' + HEX64[:40] + '"}',
        "session &quot;" + ULID + "&quot;",
    ],
)
def test_a_secret_in_any_text_file_is_a_hit_with_file_and_line(tmp_path, line):
    (tmp_path / "frames.jsonl").write_text("clean\n" + line + "\n", encoding="utf-8")

    hits = scan_folder(tmp_path)

    assert [(h.file, h.line) for h in hits] == [("frames.jsonl", 2)]
    assert HEX64[:40] not in str(hits) and ULID not in str(hits)


@pytest.mark.parametrize(
    "line",
    [
        '{"session":"R"}',
        "wss://h/s?EIO=4&session=R",
        "lobby_session%3DR",
        '{"maxSessionSec":3600}',
        '{"serverSeedHash":"' + HEX64 + '","clientSeed":"' + HEX64 + '","nickname":"User344094"}',
        HEX64 + "  report.html",
        "the slot_core_settings key of sessionStorage is checked by hand",
    ],
)
def test_public_and_already_redacted_values_pass(tmp_path, line):
    (tmp_path / "report.html").write_text(line, encoding="utf-8")

    assert scan_folder(tmp_path) == []


def test_files_in_sub_folders_are_scanned_and_images_are_not(tmp_path):
    (tmp_path / "screenshots").mkdir()
    (tmp_path / "screenshots" / "01.png").write_bytes(b"\x89PNG session=" + HEX64.encode())
    (tmp_path / "screenshots" / "notes.txt").write_text("session=" + HEX64, encoding="utf-8")

    assert [h.file for h in scan_folder(tmp_path)] == ["screenshots/notes.txt"]


def test_a_text_file_that_cannot_be_read_as_utf8_is_a_hit_not_a_pass(tmp_path):
    (tmp_path / "frames.jsonl").write_bytes(b"\xff\xfe\x00secret")

    assert [(h.file, h.kind) for h in scan_folder(tmp_path)] == [("frames.jsonl", "unreadable")]


def test_an_empty_folder_is_a_refusal(tmp_path):
    with pytest.raises(EmptyEvidenceError):
        scan_folder(tmp_path)


def test_the_committed_evidence_folders_pass():
    folders = [p for p in (WORKLOG / "tools/testdata/deployment" / "report" / "evidence").glob("*/*") if p.is_dir()]

    assert len(folders) >= 14
    assert {str(f.name): scan_folder(f) for f in folders if scan_folder(f)} == {}


def test_cli_exit_codes(tmp_path, capsys):
    assert main([str(tmp_path)]) == 2  # nothing to scan
    (tmp_path / "a.txt").write_text("fine", encoding="utf-8")
    assert main([str(tmp_path)]) == 0
    (tmp_path / "a.txt").write_text("session=" + HEX64, encoding="utf-8")
    assert main([str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert "a.txt:1" in output and HEX64 not in output
    assert main([]) == 2


@pytest.mark.parametrize("name", ["capture.har", "frames.ndjson", "config.yaml", "debug.xml", "secrets.env", "noext"])
def test_a_file_of_any_other_kind_is_scanned_too(tmp_path, name):
    """Review finding 2: an unknown suffix is not a pass."""
    (tmp_path / "frames.jsonl").write_text("clean", encoding="utf-8")
    (tmp_path / name).write_text("session=" + HEX64, encoding="utf-8")

    assert [h.file for h in scan_folder(tmp_path)] == [name]


def test_a_video_cannot_be_read_so_it_is_not_reported_clean(tmp_path):
    (tmp_path / "bug.webm").write_bytes(b"\x1a\x45\xdf\xa3\x00\xff\xfe")

    assert [(h.file, h.kind) for h in scan_folder(tmp_path)] == [("bug.webm", "unreadable")]


@pytest.mark.parametrize(
    "line",
    [
        '[{"name":"session","value":"' + HEX64 + '"}]',
        '{"name": "Authorization", "value": "Bearer ' + HEX64[:32] + '"}',
        "Cookie: sid=" + HEX64[:32] + "; theme=dark",
        "set-cookie: id=" + HEX64[:32],
        "Authorization: Bearer " + HEX64[:32],
        "x?session_id=ABCDEFGHIJKLMNOPQRSTUVWX",
        "x?session%253D" + HEX64[:32],
    ],
)
def test_header_shapes_and_other_url_spellings_are_hits(tmp_path, line):
    (tmp_path / "notes.txt").write_text(line, encoding="utf-8")

    hits = scan_folder(tmp_path)

    assert [h.file for h in hits] == ["notes.txt"]
    assert HEX64[:32] not in str(hits)


def test_a_key_and_its_value_on_two_lines_are_a_hit(tmp_path):
    (tmp_path / "a.json").write_text('{\n"sessionId":\n"abc123"\n}', encoding="utf-8")

    assert [h.file for h in scan_folder(tmp_path)] == ["a.json"]


def test_an_aria_tree_that_names_cookie_consent_is_clean(tmp_path):
    (tmp_path / "aria.txt").write_text('- region "Cookie consent":\n  - text: We use cookies.\n  - button "Reject"', encoding="utf-8")

    assert scan_folder(tmp_path) == []


def test_the_text_of_a_pdf_is_read_and_checked(tmp_path, monkeypatch):
    """The report folder holds a PDF: its text is scanned, not refused as unreadable."""
    import common.evidence_scan as scan

    (tmp_path / "report.pdf").write_bytes(b"%PDF-1.4 binary \xff")
    monkeypatch.setattr(scan, "_pdf_text", lambda path: "clean text")
    assert scan_folder(tmp_path) == []
    monkeypatch.setattr(scan, "_pdf_text", lambda path: "session=" + HEX64)
    assert [h.file for h in scan_folder(tmp_path)] == ["report.pdf"]


def test_a_pdf_that_cannot_be_parsed_is_a_hit(tmp_path):
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf \xff\xfe")

    assert [(h.file, h.kind) for h in scan_folder(tmp_path)] == [("broken.pdf", "unreadable")]


def test_the_cli_names_the_images_it_did_not_read(tmp_path, capsys):
    """Reviewer F3: a picture can hold what no text check sees."""
    (tmp_path / "a.txt").write_text("fine", encoding="utf-8")
    (tmp_path / "screenshots").mkdir()
    (tmp_path / "screenshots" / "01.png").write_bytes(b"x")

    assert main([str(tmp_path)]) == 0
    assert "images not read, look at them (1): screenshots/01.png" in capsys.readouterr().out


def test_a_secret_shown_in_a_picture_is_a_hit_when_pictures_are_read(tmp_path):
    (tmp_path / "shot.png").write_bytes(b"\x89PNG")  # never decoded: the reader is faked

    hits = scan_folder(tmp_path, reader=lambda path: ["Balance", "session=" + HEX64])

    assert [(h.file, h.kind) for h in hits] == [("shot.png", "in-picture")]
    assert HEX64[:40] not in str(hits)


def test_a_picture_the_reader_cannot_open_is_never_a_pass(tmp_path):
    (tmp_path / "shot.png").write_text("x", encoding="utf-8")

    def broken(path):
        raise OSError("not a picture")

    assert [(h.file, h.kind) for h in scan_folder(tmp_path, reader=broken)] == [("shot.png", "unreadable")]
