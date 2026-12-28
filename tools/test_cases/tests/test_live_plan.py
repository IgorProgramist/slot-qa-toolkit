"""F02 Task 4: the queue of live runs of every slot, its check before it starts and its summary after."""

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import kit  # noqa: E402
import live_plan  # noqa: E402
from run_bonuses import load_plans  # noqa: E402

ROOT = Path("I:/anywhere/tools/testdata/testing/all_slots_2026-12-23")


def _jobs(phase: int = 1) -> dict[str, dict]:
    jobs = live_plan.jobs(kit.slots(), load_plans(), ROOT, phase, "2026-12-23")
    assert len({job["id"] for job in jobs}) == len(jobs)
    return {job["id"]: job for job in jobs}


def test_every_slot_gets_its_window_matrix_spins_and_rules_passes() -> None:
    jobs = _jobs()
    slots = [slot.name for slot in kit.slots()]

    assert all(f"{kind}_{name}" in jobs for name in slots for kind in ("matrix", "spins", "rules", "howto_es"))
    assert sorted(job for job in jobs if job.startswith("paytable_es_")) == ["paytable_es_slot_santas_jugs",
                                                                              "paytable_es_slot_sekhmets_jugs"]
    stores = sorted(job.removeprefix("store_slot_") for job in jobs if job.startswith("store_"))
    assert stores == ["christmas_coin", "glifo", "glifo_lighthouse", "halloween_coin", "joker_256_ways", "joker_coin",
                      "joker_coin2", "milk", "santas_jugs", "sekhmets_jugs"]


def test_a_run_of_the_queue_is_once_paced_and_on_the_given_screen() -> None:
    jobs = _jobs()

    assert all(job["once"] and job["retries"] == 0 and job["pause_s"] == 5 for job in jobs.values())
    spins = jobs["spins_slot_milk"]
    assert spins["argv"][:5] == ["py", "-3.14", "-I", "-X", "utf8"]
    assert spins["argv"][-6:] == ["--viewport", "1920x1080", "--evidence", str(ROOT), "--pause", "5"]
    assert "--keep-screenshots" in spins["argv"] and spins["argv"][spins["argv"].index("--spins") + 1] == "3"
    assert spins["timeout_s"] == 1380 and jobs["store_slot_glifo"]["timeout_s"] == 1200
    assert jobs["store_slot_glifo"]["argv"][jobs["store_slot_glifo"]["argv"].index("--press") + 1] == "@109,553"
    howto = jobs["howto_es_slot_santas_jugs"]["argv"]
    assert howto[howto.index("--lang") + 1] == "es" and howto[howto.index("--press") + 1] == "Menú|¿Cómo jugar?"
    # GLIFO in Spanish opens with a JUGAR window that the capture does not press by itself (queue of 12-23)
    glifo = jobs["howto_es_slot_glifo_lighthouse"]["argv"]
    assert glifo[glifo.index("--press") + 1] == "JUGAR|Menú|¿Cómo jugar?"
    matrix = jobs["matrix_slot_milk"]["argv"]
    assert matrix[0] == "node" and matrix[-2:] == ["--out", str(ROOT / "slot_milk" / "matrix")]


def test_the_buttons_that_failed_in_the_queue_are_replaced() -> None:
    jobs = _jobs()

    def pressed(job: str) -> str:
        return jobs[job]["argv"][jobs[job]["argv"].index("--press") + 1]

    # Milk's "Buy bonus" is in the accessibility tree but a click on it times out: the STORE button is on the canvas.
    assert pressed("store_slot_milk") == "@956,882"
    # GLIFO Lighthouse: @110,450 was read on a 1488x874 window; at 1920x1080 the STORE button is lower (picture of 12-23).
    assert pressed("store_slot_glifo_lighthouse") == "@109,553"
    assert load_plans()["slot_glifo_lighthouse"]["open"] == "@109,553"
    # Joker 777 has no Paytable in its menu.
    assert pressed("rules_slot_joker_777") == "Menu|How to play?"
    assert pressed("rules_slot_milk") == "Menu|Paytable"


def test_writing_without_a_root_does_not_touch_a_folder_whose_queue_has_run(tmp_path, monkeypatch, capsys) -> None:
    (tmp_path / "ledger.jsonl").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(live_plan, "ROOT", tmp_path)

    assert live_plan.main(["--phase", "2", "--write"]) == 2
    assert "--root" in capsys.readouterr().err and not list(tmp_path.glob("jobs_*.jsonl"))
    assert live_plan.main(["--phase", "2", "--write", "--root", str(tmp_path)]) == 0


def test_the_purchases_are_one_job_per_bonus_with_more_time_than_the_capture() -> None:
    jobs = _jobs(phase=2)
    plans = load_plans()

    assert len(jobs) == sum(len(plan["buys"]) for plan in plans.values())
    job = jobs["buy_slot_santas_jugs_sack"]
    assert job["argv"][job["argv"].index("--only") + 1] == "sack" and job["timeout_s"] > 1800 and job["once"]


def test_the_browser_pass_spins_once_in_two_more_browsers() -> None:
    jobs = _jobs(phase=3)
    slots = [slot.name for slot in kit.slots()]

    assert sorted(jobs) == sorted(f"{browser}_{name}" for name in slots for browser in ("firefox", "msedge"))
    argv = jobs["firefox_slot_milk"]["argv"]
    assert argv[argv.index("--browser") + 1] == "firefox" and argv[argv.index("--spins") + 1] == "1"


def _slot_with_aria(tmp_path: Path, name: str, aria: str) -> kit.Slot:
    run = tmp_path / "tools/testdata/deployment" / "report" / "evidence" / name / "2026-12-22_live"
    run.mkdir(parents=True)
    (run / "frames.jsonl").write_text("x", encoding="utf-8")
    (run / "aria_snapshot.txt").write_text(aria, encoding="utf-8")
    return kit.Slot(name, tmp_path)


def test_the_check_names_every_button_nobody_has_seen(tmp_path) -> None:
    own = _slot_with_aria(tmp_path, "slot_a", '- button "Menu"\n')
    other = _slot_with_aria(tmp_path, "slot_b", '- button "Paytable"\n')
    jobs = [{"id": "rules_slot_a", "argv": ["x", "slot_a", "--press", "Menu|Paytable|Nope|@1,2|see:text"]}]

    missing, assumed = live_plan.check(jobs, [own, other])

    assert missing == ["rules_slot_a: Nope"] and assumed == ["rules_slot_a: Paytable"]


def test_the_summary_says_how_each_job_ended(tmp_path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    rows = [{"id": "spins_slot_milk", "status": "started"}, {"id": "spins_slot_milk", "status": "dead", "exit": 1},
            {"id": "_halt_1", "status": "halted", "job": "spins_slot_milk", "line": "HTTP 429 "},
            {"id": "matrix_slot_glifo", "status": "done", "exit": 0}]
    ledger.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "spins_slot_milk.log").write_text("step: x\ncapture failed (exit 5): HTTP 429\n\n", encoding="utf-8")

    out = live_plan.summary(ledger, tmp_path)

    with out.open(encoding="utf-8-sig", newline="") as handle:
        table = {row["job"]: row for row in csv.DictReader(handle)}
    assert out.name == "summary.csv" and set(table) == {"spins_slot_milk", "matrix_slot_glifo"}
    assert table["spins_slot_milk"] == {"slot": "slot_milk", "job": "spins_slot_milk", "status": "dead",
                                        "last_line": "capture failed (exit 5): HTTP 429"}
    assert table["matrix_slot_glifo"]["status"] == "done" and table["matrix_slot_glifo"]["last_line"] == ""


def test_a_written_queue_keeps_its_folder_out_of_git(tmp_path) -> None:
    path = live_plan.write([{"id": "a", "argv": ["x"]}], tmp_path / "run", 1)

    assert path.name == "jobs_phase1.jsonl" and json.loads(path.read_text(encoding="utf-8"))["id"] == "a"
    assert (tmp_path / "run" / ".gitignore").read_text(encoding="utf-8").split() == [
        "*", "!.gitignore", "!jobs_*.jsonl", "!ledger.jsonl", "!summary.csv"]


def test_the_phone_pass_spins_every_slot_without_a_window_size() -> None:
    jobs = _jobs(phase=4)

    assert sorted(jobs) == sorted(f"android_{slot.name}" for slot in kit.slots())
    argv = jobs["android_slot_milk"]["argv"]
    assert "--android" in argv and "--viewport" not in argv and jobs["android_slot_milk"]["pause_s"] == 5


# Without it a hung run waits for the whole time limit, half an hour of silence on a phone.
@pytest.mark.parametrize("phase", [1, 2, 3, 4])
def test_every_job_is_ended_when_it_falls_silent(phase: int) -> None:
    assert all(30 <= job["stall_s"] <= job["timeout_s"] for job in _jobs(phase).values())
