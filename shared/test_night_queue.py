import json, subprocess, sys, time

import pytest

import night_queue as q

OK = [sys.executable, "-c", "print('hi')"]
BAD = [sys.executable, "-c", "raise SystemExit(3)"]
SLOW = [sys.executable, "-c", "import time; time.sleep(30)"]


def write_jobs(tmp_path, jobs):
    p = tmp_path / "jobs.jsonl"
    p.write_text("\n".join(json.dumps(j) for j in jobs), encoding="utf-8")
    return str(p), str(tmp_path / "ledger.jsonl")


def rows(path):
    return [json.loads(l) for l in open(path, encoding="utf-8")]


def test_jobs_run_in_order_and_are_recorded(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}, {"id": "b", "argv": OK}])
    q.run(j, l)
    assert [(r["id"], r["status"]) for r in rows(l)] == [("a", "done"), ("b", "done")]


def test_failure_retries_then_dead_letters_and_queue_continues(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": BAD, "retries": 1}, {"id": "b", "argv": OK}])
    q.run(j, l)
    r = rows(l)
    assert (r[0]["status"], r[0]["attempts"], r[0]["exit"]) == ("dead", 2, 3)
    assert r[1]["status"] == "done"


def test_finished_jobs_are_not_run_again_after_restart(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    q.run(j, l)
    q.run(j, l)
    assert len(rows(l)) == 1


def test_dead_job_is_not_retried_after_restart(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": BAD}])
    q.run(j, l)
    q.run(j, l)
    assert len(rows(l)) == 1


def test_timeout_counts_as_failure(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": SLOW, "timeout_s": 1}])
    q.run(j, l)
    assert rows(l)[0]["status"] == "dead" and rows(l)[0]["exit"] == "timeout"


def test_missing_program_is_a_failure_not_a_crash(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": ["no_such_program_x"]}])
    q.run(j, l)
    assert rows(l)[0]["status"] == "dead"


def test_stop_file_halts_before_next_job(tmp_path):
    stop = tmp_path / "stop"
    stop.write_text("")
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    q.run(j, l, stop_file=str(stop))
    assert not (tmp_path / "ledger.jsonl").exists()


def test_a_stop_asked_during_the_pause_keeps_the_job_from_starting(tmp_path, monkeypatch):
    stop = tmp_path / "stop"
    monkeypatch.setattr(q, "pause", lambda seconds: stop.write_text(""))
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK, "pause_s": 1}])
    q.run(j, l, stop_file=str(stop))
    assert not (tmp_path / "ledger.jsonl").exists()


def test_bad_job_line_stops_before_running_anything(tmp_path):
    p = tmp_path / "jobs.jsonl"
    p.write_text('{"id": "a", "argv": []}\n', encoding="utf-8")
    try:
        q.load_jobs(str(p))
    except ValueError:
        return
    raise AssertionError("empty argv accepted")


def test_torn_last_ledger_line_is_skipped_and_job_runs_again(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}, {"id": "b", "argv": OK}])
    open(l, "w", encoding="utf-8").write('{"id": "a", "status": "done"}\n{"id": "b", "sta')
    q.run(j, l)
    assert q.summary(j, l)["done"] == 2


def test_next_row_does_not_glue_to_a_torn_line(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "b", "argv": OK}])
    open(l, "w", encoding="utf-8").write('{"id": "x", "sta')
    q.run(j, l)
    assert q.finished(l)["b"]["status"] == "done"


def test_once_job_cut_off_mid_run_is_not_run_again(tmp_path):
    mark = tmp_path / "ran"
    argv = [sys.executable, "-c", f"open(r'{mark}', 'w').write('x')"]
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": argv, "once": True}])
    open(l, "w", encoding="utf-8").write('{"id": "a", "status": "started"}\n')
    q.run(j, l)
    assert not mark.exists()
    assert q.finished(l)["a"]["status"] == "interrupted"


def test_plain_job_cut_off_mid_run_runs_again(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    open(l, "w", encoding="utf-8").write('{"id": "a", "status": "started"}\n')
    q.run(j, l)
    assert q.finished(l)["a"]["status"] == "done"


def test_once_job_records_start_before_it_runs(tmp_path):
    l = tmp_path / "ledger.jsonl"
    argv = [sys.executable, "-c", f"import sys; sys.exit(0 if 'started' in open(r'{l}').read() else 9)"]
    j, l2 = write_jobs(tmp_path, [{"id": "a", "argv": argv, "once": True}])
    q.run(j, l2)
    assert q.finished(l2)["a"]["status"] == "done"


def test_once_job_is_not_retried_after_failure(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": BAD, "once": True, "retries": 3}])
    q.run(j, l)
    assert q.finished(l)["a"]["attempts"] == 1


def test_interrupted_counts_as_dead_in_summary(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK, "once": True}])
    open(l, "w", encoding="utf-8").write('{"id": "a", "status": "started"}\n')
    q.run(j, l)
    assert q.summary(j, l)["dead_ids"] == ["a"]


def test_keeps_machine_awake_during_run_and_releases_after(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(q, "set_execution_state", lambda flags: calls.append(flags) or 1)
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": BAD}])
    q.run(j, l)
    assert calls == [q.ES_CONTINUOUS | q.ES_SYSTEM_REQUIRED, q.ES_CONTINUOUS]


def test_real_execution_state_call_succeeds():
    assert q.set_execution_state(q.ES_CONTINUOUS) != 0


def test_failed_awake_request_is_written_down(tmp_path, monkeypatch):
    monkeypatch.setattr(q, "set_execution_state", lambda flags: 0)
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    q.run(j, l)
    assert any(r["status"] == "awake_failed" for r in rows(l))


def test_clock_gap_is_recorded_as_sleep(tmp_path):
    l = str(tmp_path / "ledger.jsonl")
    assert q.check_gap(l, 1000, 1500, limit=90) is True
    assert rows(l)[0]["status"] == "sleep" and rows(l)[0]["seconds"] == 500


def test_normal_tick_is_not_sleep(tmp_path):
    l = str(tmp_path / "ledger.jsonl")
    assert q.check_gap(l, 1000, 1030, limit=90) is False
    assert not (tmp_path / "ledger.jsonl").exists()


def test_summary_ignores_sleep_rows_and_reports_them(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    q.check_gap(l, 1000, 1500, limit=90)
    q.run(j, l)
    s = q.summary(j, l)
    assert (s["total"], s["done"], s["sleeps"]) == (1, 1, 1)


def test_summary_counts(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}, {"id": "b", "argv": BAD}])
    q.run(j, l)
    assert q.summary(j, l) == {"total": 2, "done": 1, "dead": 1, "waiting": 0, "dead_ids": ["b"], "halted": [], "sleeps": 0}


def test_job_output_is_logged_and_echoed_with_its_id(tmp_path, capsys):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    q.run(j, l, logs=str(tmp_path / "logs"))
    assert (tmp_path / "logs" / "a.log").read_text(encoding="utf-8").strip() == "hi"
    assert "[a] hi" in capsys.readouterr().out


def test_a_silent_job_is_killed_as_stalled(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": SLOW, "stall_s": 1}])
    started = time.time()
    q.run(j, l)
    assert rows(l)[0]["exit"] == "stall" and time.time() - started < 15


def test_the_kill_takes_the_grandchild_too(tmp_path):
    mark = tmp_path / "grandchild_lived"
    child = f"import time; time.sleep(4); open(r'{mark}', 'w').write('x')"
    parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(30)"
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": [sys.executable, "-c", parent], "stall_s": 1}])
    q.run(j, l)
    time.sleep(5)
    assert not mark.exists()


def test_a_timeout_takes_the_grandchild_too_without_any_option(tmp_path):
    """A plain job must not leave a browser behind either."""
    mark = tmp_path / "grandchild_lived"
    child = f"import time; time.sleep(4); open(r'{mark}', 'w').write('x')"
    parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(30)"
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": [sys.executable, "-c", parent], "timeout_s": 1}])
    q.run(j, l)
    time.sleep(5)
    assert rows(l)[0]["exit"] == "timeout" and not mark.exists()


def test_a_failed_job_that_printed_the_halt_line_is_not_retried(tmp_path):
    """Retrying against a server that just answered 429 is the one thing the halt line exists to prevent."""
    hit = [sys.executable, "-c", "import sys; print('HTTP 429 x'); sys.exit(1)"]
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": hit, "retries": 2}, {"id": "b", "argv": OK}])
    q.run(j, l, halt_on="HTTP 429")
    assert [r["status"] for r in rows(l)] == ["dead", "halted"] and rows(l)[0]["attempts"] == 1


def test_a_job_that_keeps_printing_is_not_stalled(tmp_path):
    chatty = [sys.executable, "-c", "import time\nfor i in range(10): print(i, flush=True); time.sleep(0.3)"]
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": chatty, "stall_s": 2}])
    q.run(j, l)
    assert rows(l)[0]["status"] == "done"


def test_a_child_left_behind_by_a_failed_job_is_closed(tmp_path):
    """A browser that survives a crashed run would collide with the next live job."""
    mark = tmp_path / "child_lived"
    child = f"import time; time.sleep(3); open(r'{mark}', 'w').write('x')"
    parent = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {child!r}], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); sys.exit(1)"
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": [sys.executable, "-c", parent]}])
    q.run(j, l)
    time.sleep(4)
    assert not mark.exists()


def test_a_bad_line_added_during_a_run_is_said_once(tmp_path, capsys):
    jobs = tmp_path / "jobs.jsonl"
    spoil = f"open(r'{jobs}', 'a').write('\\n' + '{{\"id\": \"a\", \"argv\": [\"x\"]}}')"
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": [sys.executable, "-c", spoil]}, {"id": "b", "argv": OK}])
    q.run(j, l, follow=True)
    assert capsys.readouterr().out.count("jobs file not reloaded") == 1
    assert [r["id"] for r in rows(l)] == ["a", "b"]


def test_the_summary_says_that_the_queue_was_halted(tmp_path):
    hit = [sys.executable, "-c", "print('HTTP 429 x')"]
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": hit}, {"id": "b", "argv": OK}])
    q.run(j, l, halt_on="HTTP 429")
    assert q.summary(j, l)["halted"] == ["a"]


def test_a_matching_line_halts_the_whole_queue(tmp_path):
    hit = [sys.executable, "-c", "print('capture failed: HTTP 429 host/path')"]
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": hit}, {"id": "b", "argv": OK}])
    q.run(j, l, halt_on="HTTP 429")
    assert [r["status"] for r in rows(l)] == ["done", "halted"]
    assert rows(l)[1]["job"] == "a" and "429" in rows(l)[1]["line"]


def appending_job(jobs_file):
    late = json.dumps({"id": "late", "argv": OK})
    return [sys.executable, "-c", f"open(r'{jobs_file}', 'a', encoding='utf-8').write(chr(10) + {late!r})"]


def test_follow_runs_a_job_appended_while_the_queue_works(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": appending_job(tmp_path / "jobs.jsonl")}])
    q.run(j, l, follow=True)
    assert [r["id"] for r in rows(l)] == ["a", "late"]


def test_without_follow_an_appended_job_waits_for_the_next_start(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": appending_job(tmp_path / "jobs.jsonl")}])
    q.run(j, l)
    assert [r["id"] for r in rows(l)] == ["a"]


def test_pause_is_taken_before_the_job(tmp_path, monkeypatch):
    waited = []
    monkeypatch.setattr(q, "pause", waited.append, raising=False)
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK, "pause_s": 120}])
    q.run(j, l)
    assert waited == [120]


@pytest.mark.parametrize("argv, code", [(OK, 0), (BAD, 1), (None, 2)])
def test_the_command_tells_a_dead_job_by_its_exit_code(tmp_path, argv, code):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": argv}] if argv else [])
    done = subprocess.run([sys.executable, q.__file__, j, l], capture_output=True, timeout=120)
    assert done.returncode == code


def test_a_stop_file_left_behind_is_not_a_finished_queue(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    stop = tmp_path / "stop"
    stop.write_text("", encoding="utf-8")
    done = subprocess.run([sys.executable, q.__file__, j, l, "--stop-file", str(stop)], capture_output=True, timeout=120)
    assert done.returncode == 1


def test_a_dead_job_runs_again_only_when_asked(tmp_path):
    marker = tmp_path / "ok_now"
    argv = [sys.executable, "-c", f"import os,sys; sys.exit(0 if os.path.exists(r'{marker}') else 1)"]
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": argv}])
    q.run(j, l)
    marker.write_text("", encoding="utf-8")
    q.run(j, l)
    assert [r["status"] for r in rows(l)] == ["dead"]
    done = subprocess.run([sys.executable, q.__file__, j, l, "--retry-dead"], capture_output=True, timeout=120)
    assert done.returncode == 0 and rows(l)[-1]["status"] == "done"


def test_a_halt_of_an_earlier_run_does_not_colour_this_one(tmp_path):
    j, l = write_jobs(tmp_path, [{"id": "a", "argv": OK}])
    q.append_row(l, {"id": "_halt_1", "status": "halted", "job": "zzz", "line": "old", "at": "2020-01-01T00:00:00Z"})
    done = subprocess.run([sys.executable, q.__file__, j, l], capture_output=True, timeout=120)
    assert done.returncode == 0


def test_no_sleep_lock_is_needed_outside_windows(monkeypatch):
    monkeypatch.setattr(q.os, "name", "posix")

    assert q.set_execution_state(0) == 1


def test_a_job_whose_log_cannot_be_opened_is_never_started(tmp_path):
    marker = tmp_path / "ran.txt"
    job = {"id": "no/such", "argv": [sys.executable, "-c", f"open(r'{marker}', 'w').close()"]}

    code, _ = q.attempt(job, logs=str(tmp_path))
    time.sleep(1.5)

    assert code == "not_started" and not marker.exists()
