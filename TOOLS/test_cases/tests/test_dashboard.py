"""F03 tool 4: one page, bugs by slots, a picture in a failing cell that has one."""

import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dashboard  # noqa: E402
import kit  # noqa: E402
from screen_verdicts import Verdict  # noqa: E402

BUGS = [{"id": "BUG-02", "severity": "Low", "title": "Small <b>", "slots": ["slot_b"]},
        {"id": "BUG-07", "severity": "High (x)", "title": "Big", "slots": ["slot_a", "slot_b"]}]


def _page(tmp_path: Path) -> str:
    Image.new("RGB", (4, 4)).save(tmp_path / "p.png")
    seen = [Verdict("slot_a", "sound_window", "", "BUG-07", "fail", "кнопки за екраном", "p.png")]
    return dashboard.build(BUGS, seen, ["slot_a", "slot_b"], tmp_path)


def test_a_lost_verdict_file_is_said_and_fails_the_build(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(dashboard, "BASE", tmp_path)

    assert dashboard.main() == 1
    assert "screen_verdicts.csv" in capsys.readouterr().err


def test_a_row_per_bug_high_first_and_a_mark_only_on_its_slots(tmp_path) -> None:
    rows = _page(tmp_path).split("<tr>")[2:]

    assert "BUG-07" in rows[0] and "BUG-02" in rows[1]
    assert rows[0].count('class="fail"') == 2 and rows[1].count('class="fail"') == 1
    assert "Small &lt;b&gt;" in rows[1]


def test_the_cell_with_a_verdict_picture_shows_it_and_says_what_was_seen(tmp_path) -> None:
    rows = _page(tmp_path).split("<tr>")[2:]

    assert rows[0].count("data:image/") == 1 and "кнопки за екраном" in rows[0] and "data:image/" not in rows[1]


def test_a_verdict_whose_picture_was_not_shipped_shows_the_words(tmp_path) -> None:
    seen = [Verdict("slot_a", "sound_window", "", "BUG-07", "fail", "кнопки за екраном", "gone.png")]

    page = dashboard.build(BUGS, seen, ["slot_a", "slot_b"], tmp_path)

    assert "кнопки за екраном" in page and "data:image/" not in page
