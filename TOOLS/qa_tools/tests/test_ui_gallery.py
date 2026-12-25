"""One page of a UI run: which slot fails at which size, the place drawn in red, only what is not known by design."""

import csv
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui_gallery  # noqa: E402

HITS = "size,button,taken_by,share,from_px,to_px,height_px,x,y,w,h\n"
TEXT = "size,kind,text,x,y,w,h\n"


def put_run(runs: Path, name: str, sizes: list[str], hits: str = "", texts: str = "") -> None:
    folder = runs / name
    folder.mkdir(parents=True)
    for size in sizes:
        Image.new("RGB", (200, 300), "white").save(folder / f"game_{size}.png")
    (folder / "hits.csv").write_text(HITS + hits, encoding="utf-8")
    (folder / "text_issues.csv").write_text(TEXT + texts, encoding="utf-8")


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    root = tmp_path / "runs"
    put_run(root, "slot_a_phone", ["phone_360x640", "phone_800x265"],
            hits='phone_360x640,"Spin","Store <b>",7,0,9,72,40,100,60,60\n'
                 'phone_360x640,"Decrease bet","Spin",12,5,27,32,10,200,30,30\n'
                 'phone_800x265,"Increase bet","Spin",80,0,50,56,10,10,30,30\n',
            texts='phone_800x265,cut off,"Las ganancias",5,250,80,12\n')
    put_run(root, "slot_b_phone", ["phone_360x640"])
    return root


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_known_design_overlaps_are_left_out_and_the_rest_is_listed(runs, tmp_path):
    out = tmp_path / "out"

    assert ui_gallery.main(["--runs", str(runs), "--out", str(out)]) == 1

    found = read_csv(out / "findings.csv")
    assert [(f["slot"], f["where"], f["button"], f["taken_by"], f["kind"]) for f in found] == [
        ("slot_a", "phone_360x640", "Spin", "Store <b>", "tap taken"),
        ("slot_a", "phone_800x265", "Increase bet", "Spin", "tap taken"),  # far beyond the share the design takes
        ("slot_a", "phone_800x265", "Las ganancias", "", "cut off"),
    ]


def test_the_place_is_drawn_in_red_on_a_copy_of_the_picture(runs, tmp_path):
    out = tmp_path / "out"
    ui_gallery.main(["--runs", str(runs), "--out", str(out)])

    marked = Image.open(out / "marked" / "slot_a_phone_phone_360x640.png").convert("RGB")
    assert marked.getpixel((40, 130)) == (255, 0, 0)  # the left edge of the Spin box
    assert marked.getpixel((70, 130)) == (255, 255, 255)  # inside stays as it was
    assert Image.open(runs / "slot_a_phone" / "game_phone_360x640.png").convert("RGB").getpixel((40, 130)) == (255, 255, 255)


def test_the_page_shows_every_slot_and_size_and_escapes_the_names_of_the_game(runs, tmp_path):
    out = tmp_path / "out"
    ui_gallery.main(["--runs", str(runs), "--out", str(out)])

    page = (out / "gallery.html").read_text(encoding="utf-8")
    assert "slot_a" in page and "slot_b" in page and "phone_800x265" in page
    assert "Store &lt;b&gt;" in page and "Store <b>" not in page
    assert 'class="ok"' in page and 'class="bad"' in page and 'class="none"' in page  # slot_b was not measured at 800x265


def test_a_draft_per_slot_and_defect_with_its_sizes_and_picture(runs, tmp_path):
    out = tmp_path / "out"
    ui_gallery.main(["--runs", str(runs), "--out", str(out)])

    drafts = json.loads((out / "drafts.json").read_text(encoding="utf-8"))
    assert len(drafts) == 3
    first = drafts[0]
    assert first["slot"] == "slot_a" and first["id"] == "BUG-??" and first["severity"].startswith("Low")
    assert "phone_360x640" in first["environment"] and first["images"] == ["marked/slot_a_phone_phone_360x640.png"]
    assert {"line", "title", "status", "steps", "expected", "actual", "seen", "round_ids", "slots"} <= set(first)


def test_screens_of_a_language_are_read_too(tmp_path):
    folder = tmp_path / "runs" / "screens_slot_a_es"
    folder.mkdir(parents=True)
    Image.new("RGB", (200, 300), "white").save(folder / "sideways.png")
    (folder / "hits.csv").write_text("screen,button,taken_by,share,from_px,to_px,height_px,x,y,w,h\n"
                                     'sideways,"Bonus Buy","outside the frame",10,102,120,120,5,5,20,20\n', encoding="utf-8")

    assert ui_gallery.main(["--runs", str(tmp_path / "runs"), "--out", str(tmp_path / "out")]) == 1

    [found] = read_csv(tmp_path / "out" / "findings.csv")
    assert (found["slot"], found["where"]) == ("slot_a", "es sideways")


def test_a_clean_run_is_zero_and_no_run_at_all_is_an_error(tmp_path, capsys):
    put_run(tmp_path / "runs", "slot_b_desktop", ["desktop_1280x720"])

    assert ui_gallery.main(["--runs", str(tmp_path / "runs"), "--out", str(tmp_path / "out")]) == 0
    assert ui_gallery.main(["--runs", str(tmp_path / "empty"), "--out", str(tmp_path / "out2")]) == 2
    assert "no run folder" in capsys.readouterr().err


def test_a_run_that_wrote_no_result_is_not_a_clean_run(tmp_path, capsys):
    put_run(tmp_path / "runs", "slot_a_phone", ["phone_360x640"])
    (tmp_path / "runs" / "slot_b_desktop").mkdir()
    assert ui_gallery.main(["--runs", str(tmp_path / "runs"), "--out", str(tmp_path / "out")]) == 1
    assert "not measured: slot_b_desktop" in capsys.readouterr().out
