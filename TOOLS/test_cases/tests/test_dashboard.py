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


def test_a_row_per_bug_high_first_and_a_mark_only_on_its_slots(tmp_path) -> None:
    rows = _page(tmp_path).split("<tr>")[2:]

    assert "BUG-07" in rows[0] and "BUG-02" in rows[1]
    assert rows[0].count('class="fail"') == 2 and rows[1].count('class="fail"') == 1
    assert "Small &lt;b&gt;" in rows[1]


def test_the_cell_with_a_verdict_picture_shows_it_and_says_what_was_seen(tmp_path) -> None:
    rows = _page(tmp_path).split("<tr>")[2:]

    assert rows[0].count("data:image/") == 1 and "кнопки за екраном" in rows[0] and "data:image/" not in rows[1]


def test_the_real_data_gives_every_bug_and_every_slot() -> None:
    content = json.loads((kit.BASE / "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports/report_content.json").read_text(encoding="utf-8"))
    slots = [slot.name for slot in kit.slots()]

    page = dashboard.build(content["bugs"], dashboard.load(kit.BASE), slots, kit.BASE)

    assert page.count("<tr>") == len(content["bugs"]) + 1 and all(slot[5:] in page for slot in slots)
    assert page.count('class="fail"') == sum(len(bug["slots"]) for bug in content["bugs"])
