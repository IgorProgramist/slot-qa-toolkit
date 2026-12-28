"""The UI checks of one night or of one question: only English, only Spanish, only 16x10, only one slot."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui_plan  # noqa: E402


def run(tmp_path: Path, *argv: str) -> list[dict]:
    assert ui_plan.main(["--out", str(tmp_path), *argv]) == 0
    jobs = [json.loads(line) for line in (tmp_path / "jobs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len({job["id"] for job in jobs}) == len(jobs)
    return jobs


def test_everything_is_the_sizes_of_phones_and_desktops_and_the_screens_in_english(tmp_path, capsys):
    jobs = run(tmp_path)

    assert len(jobs) == 36  # 12 slots: phone sizes, desktop sizes, screens
    assert all(job["argv"][0] == "node" for job in jobs)
    assert sum("--phone" in job["argv"] for job in jobs) == 12
    said = capsys.readouterr().out
    assert "night_queue.py" in said and "--halt-on" in said and "--stop-file" in said


def test_one_slot_one_language(tmp_path):
    jobs = run(tmp_path, "--what", "screens", "--slot", "slot_milk", "--lang", "es")

    [job] = jobs
    assert job["id"] == "screens_slot_milk_es"
    assert job["argv"][-2:] == ["--lang", "es"]
    assert job["argv"][job["argv"].index("--page-url") + 1] == "https://atata.games/games/slot_milk/play"  # guard-allow: a job line, never opened


def test_only_one_shape_and_only_phones(tmp_path):
    jobs = run(tmp_path, "--what", "matrix", "--shapes", "16x10,360x703", "--on", "phone")

    assert len(jobs) == 12
    assert all(job["argv"][-2:] == ["--shapes", "16x10,360x703"] and "--phone" in job["argv"] for job in jobs)


def test_a_config_file_gives_the_choice_and_the_command_line_wins(tmp_path):
    config = tmp_path / "night.json"
    config.write_text(json.dumps({"what": "screens", "slots": ["slot_milk", "slot_glifo"], "langs": ["es", "pt"]}), encoding="utf-8")

    assert {job["id"] for job in run(tmp_path / "a", "--config", str(config))} == {
        "screens_slot_milk_es", "screens_slot_milk_pt", "screens_slot_glifo_es", "screens_slot_glifo_pt"}
    assert {job["id"] for job in run(tmp_path / "b", "--config", str(config), "--lang", "uk", "--slot", "slot_milk")} == {
        "screens_slot_milk_uk"}


def test_all_languages_and_all_slots(tmp_path):
    jobs = run(tmp_path, "--what", "screens", "--lang", "all")

    assert len(jobs) == 96


@pytest.mark.parametrize(
    "argv",
    [["--slot", "slot_nope"], ["--lang", "fr"], ["--what", "money"], ["--shapes", "wide"], ["--on", "tv"]],
)
def test_a_choice_that_does_not_exist_is_refused_and_nothing_is_written(tmp_path, argv, capsys):
    assert ui_plan.main(["--out", str(tmp_path), *argv]) == 2

    assert not (tmp_path / "jobs.jsonl").exists()
    assert argv[1] in capsys.readouterr().err


def test_an_unknown_key_of_the_config_is_refused(tmp_path, capsys):
    config = tmp_path / "typo.json"
    config.write_text('{"langauges": ["es"]}', encoding="utf-8")

    assert ui_plan.main(["--out", str(tmp_path), "--config", str(config)]) == 2
    assert "langauges" in capsys.readouterr().err


def test_the_gallery_is_156_jobs_phones_first(tmp_path):
    jobs = run(tmp_path, "--what", "gallery")

    assert len(jobs) == 156
    assert ["--android", "portrait"] == jobs[0]["argv"][-2:]
    assert sum("--android" in job["argv"] for job in jobs[:12]) == 12
    assert sum("--viewport" in job["argv"] for job in jobs) == 144
    assert all("--gallery" in job["argv"] and "screens.mjs" in job["argv"][1] for job in jobs)


def test_every_gallery_job_runs_once_with_a_pause_and_a_time_limit_outside_the_evidence(tmp_path):
    for job in run(tmp_path, "--what", "gallery"):
        assert job["once"] is True and job["retries"] == 0
        assert job["pause_s"] >= 5 and job["stall_s"] == 600 and job["timeout_s"] > job["stall_s"]
        out = job["argv"][job["argv"].index("--out") + 1]
        assert "evidence" not in out and out.startswith(tmp_path.as_posix())


def test_a_gallery_cell_has_its_folder_and_its_size(tmp_path):
    jobs = {job["id"]: job["argv"] for job in run(tmp_path, "--what", "gallery", "--slot", "slot_milk")}

    sizes = {"16x9": "1920x1080", "16x10": "1280x800", "4x3": "1024x768", "3x4": "768x1024"}
    for cell, size in sizes.items():
        argv = jobs[f"gallery_slot_milk_{cell}"]
        assert argv[-2:] == ["--viewport", size] and argv[argv.index("--out") + 1].endswith(f"/games/slot_milk/{cell}")
    uk = jobs["gallery_uk_slot_milk"]
    assert uk[uk.index("--out") + 1].endswith("/languages/uk/slot_milk")
    assert uk[uk.index("--lang") + 1] == "uk" and uk[uk.index("--viewport") + 1] == "1280x720"
    assert len(jobs) == 13


def test_a_gallery_of_the_computers_only_has_no_phone_job(tmp_path):
    jobs = run(tmp_path, "--what", "gallery", "--on", "desktop", "--slot", "slot_milk", "--lang", "es")

    assert [job["id"] for job in jobs] == [
        "gallery_slot_milk_16x9", "gallery_slot_milk_16x10", "gallery_slot_milk_4x3", "gallery_slot_milk_3x4", "gallery_es_slot_milk"]
