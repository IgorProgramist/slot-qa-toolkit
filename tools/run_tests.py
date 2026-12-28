"""All three test suites of the toolkit with one command.

    py -3.14 -I tools/run_tests.py      # 0 when every suite passes, 1 otherwise
"""

import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
# How pytest, node and Playwright name a failed test.
FAILURE = re.compile(r"^(FAILED |✖|\s+x\s+\d+ |\s+\d+\) )")
SUITES = (
    ("pytest", [sys.executable, "-I", "-m", "pytest", "tools", "-q", "-p", "no:cacheprovider"]),
    ("node", ["node", "--test", "tools/ws_capture/tests/*.test.mjs"]),
    ("playwright", ["npx.cmd" if sys.platform == "win32" else "npx", "--no-install", "playwright", "test", "-c", "ws_capture"]),
)
# The line of each runner that holds the number of passed tests.
COUNTS = {"pytest": r"(\d+) passed", "node": r"pass (\d+)", "playwright": r"(\d+) passed"}


def run_to_file(command: list[str], cwd: Path, timeout: float, **_) -> subprocess.CompletedProcess:
    """Like subprocess.run, but the output goes to a file: with a pipe, a child of a hung suite keeps the wait going."""
    with tempfile.TemporaryFile() as out:
        done = subprocess.run(command, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, timeout=timeout)
        out.seek(0)
        return subprocess.CompletedProcess(command, done.returncode, out.read().decode("utf-8", "replace"), "")


def main(run: Callable[..., subprocess.CompletedProcess] = run_to_file, record: Path | None = None,
         logs: Path = Path(tempfile.gettempdir())) -> int:
    failed, totals, passed = [], [], {}
    for name, command in SUITES:
        print(f"running {name} ...", file=sys.stderr, flush=True)  # a suite may take ten minutes
        try:
            # Playwright from tools/: in the package node_modules sits there, npx looks from where it is started.
            done = run(command, cwd=TOOLS if name == "playwright" else BASE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
            code, output = done.returncode, done.stdout + done.stderr
        except (OSError, subprocess.TimeoutExpired) as error:  # a suite that hangs fails, it is not waited for
            code, output = 1, f"{type(error).__name__}: {error}"
        found = re.findall(COUNTS[name], output)
        if not code and (not found or int(found[-1]) == 0):
            code, output = 1, output + "\nno test passed"  # an empty run is not a green one
        if code:
            failed.append(name)
        skipped = re.findall(r"(\d+) skipped|skipped (\d+)", output)
        count = int("".join(skipped[-1])) if skipped else 0
        totals.append(f"{name} {found[-1] if found else '?'}" + (f" ({count} skipped)" if count else ""))
        passed[name] = int(found[-1]) if found else 0
        lines = [line for line in output.splitlines() if line.strip()]
        tail = lines[-12:] if code else lines[-3:]
        if code:
            tail = [line for line in lines[:-12] if FAILURE.match(line)][:10] + tail
        if code:  # the tail alone does not say why
            log = logs / f"failed_{name}.log"
            log.write_text(output, encoding="utf-8")
            tail = [*tail, f"full output: {log}"]
        print(f"== {name}: {'FAILED' if code else 'ok'}", *tail, sep="\n", flush=True)
    print(f"FAILED: {', '.join(failed)}" if failed else "all suites passed")
    print(f"totals: {' | '.join(totals)}")
    if record and not failed:  # the totals the pipeline page states
        record.write_text(json.dumps(passed) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(record=BASE / "tools" / "test_totals.json"))
