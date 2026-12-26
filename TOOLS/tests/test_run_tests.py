"""One command for all three suites: every suite runs, and one failure fails the run."""

import subprocess
import sys
import time

import pytest

from run_tests import SUITES, main, run_to_file


def _runner(failing: str = ""):
    calls = []

    def run(command, **kwargs):
        calls.append(" ".join(command))
        return subprocess.CompletedProcess(command, 1 if failing and failing in calls[-1] else 0, "ok line\n3 passed\npass 3\n", "")

    return calls, run


def test_a_hung_suite_ends_at_its_limit_even_with_a_child_of_its_own(tmp_path):
    child = "import time; time.sleep(15)"
    parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(15)"
    began = time.monotonic()

    with pytest.raises(subprocess.TimeoutExpired):
        run_to_file([sys.executable, "-c", parent], cwd=tmp_path, timeout=2)

    assert time.monotonic() - began < 10


def test_the_output_of_a_suite_is_read_back(tmp_path):
    done = run_to_file([sys.executable, "-c", "print('3 passed'); raise SystemExit(1)"], cwd=tmp_path, timeout=30)

    assert done.returncode == 1 and "3 passed" in done.stdout


def test_all_three_suites_run_and_a_clean_run_exits_0(capsys):
    calls, run = _runner()

    assert main(run=run) == 0
    assert len(calls) == len(SUITES) == 3
    out = capsys.readouterr().out
    assert all(name in out for name, _ in SUITES)


def test_a_failing_suite_fails_the_run_but_the_others_still_run(capsys):
    calls, run = _runner(failing="pytest")

    assert main(run=run) == 1
    assert len(calls) == 3
    assert "FAILED" in capsys.readouterr().out


def test_a_suite_that_cannot_start_is_a_failure_not_a_crash(capsys):
    def run(command, **kwargs):
        raise FileNotFoundError(2, "no such program", command[0])

    assert main(run=run) == 1
    assert "FileNotFoundError" in capsys.readouterr().out


def test_the_failing_test_is_named_even_when_it_is_far_above_the_end(capsys):
    lines = ["  x  7 capture.spec.mjs:1:1 > the broken one"] + [f"noise {i}" for i in range(40)]

    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "\n".join(lines), "")

    assert main(run=run) == 1
    assert "the broken one" in capsys.readouterr().out


def test_the_last_line_holds_the_counts_for_the_ledger(capsys):
    """Reviewers F5, F-ide5: one source for the numbers."""
    outputs = {"pytest": "470 passed in 5.5s", "node": "ℹ tests 50\nℹ pass 50\nℹ fail 0", "playwright": "  55 passed (1.4m)"}

    def run(command, **kwargs):
        name = "pytest" if "pytest" in command else "node" if command[0] == "node" else "playwright"
        return subprocess.CompletedProcess(command, 0, outputs[name], "")

    assert main(run=run) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "totals: pytest 470 | node 50 | playwright 55"


def test_the_whole_output_of_a_failed_suite_is_kept_in_a_file(tmp_path, capsys):
    def run(command, **kwargs):
        text = "first line with the reason\n" + "x\n" * 50 + "1 passed\npass 1\n"
        return subprocess.CompletedProcess(command, 1 if "playwright" in command else 0, text, "")

    assert main(run=run, logs=tmp_path) == 1
    assert "first line with the reason" in (tmp_path / "failed_playwright.log").read_text(encoding="utf-8")
    assert "failed_playwright.log" in capsys.readouterr().out
    assert not (tmp_path / "failed_pytest.log").exists()


def test_a_suite_that_hangs_is_a_failure_not_a_wait_for_ever(capsys):
    def run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    assert main(run=run) == 1
    assert "FAILED: pytest, node, playwright" in capsys.readouterr().out


def test_output_survives_a_character_the_console_cannot_show(monkeypatch):
    import io
    import sys

    from run_live import utf8_output

    shown = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(shown, encoding="cp1251"))
    utf8_output()
    print("→", flush=True)

    assert "→".encode() in shown.getvalue()
