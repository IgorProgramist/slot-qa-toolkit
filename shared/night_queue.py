"""Run a file queue of commands one at a time, with retries and a ledger.
Job line: {"id": "...", "argv": ["cmd", "arg"], "retries": 1, "timeout_s": 3600, "once": true}. No shell.
Optional job keys: "stall_s" (no output for that long: the whole process tree is killed), "pause_s" (wait before it).
A finished job is never run again, so a restart resumes where the queue stopped. A plain job cut off
mid-run runs again; a "once" job (side effects) is marked interrupted instead and never retried.
--logs keeps and prints each job's output, --follow picks up jobs added while running, --halt-on stops
the queue after a job that printed a matching line (for example a rate limit).
While running, the queue asks Windows not to sleep and records any sleep it could not prevent."""
import argparse, ctypes, json, os, re, signal, subprocess, sys, threading, time
from datetime import datetime, timezone

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
TICK_S = 30
SLEEP_GAP_S = 90
_write = threading.Lock()


def set_execution_state(flags):
    if os.name != "nt":
        return 1  # no sleep lock to ask for outside Windows
    return ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_jobs(path):
    jobs = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if not line.strip():
                continue
            j = json.loads(line)
            if not j.get("id") or not isinstance(j.get("argv"), list) or not j["argv"]:
                raise ValueError(f"bad job: {line.strip()[:120]}")
            jobs.append(j)
    if len({j["id"] for j in jobs}) != len(jobs):
        raise ValueError("duplicate job id")
    return jobs


def finished(ledger):
    if not os.path.exists(ledger):
        return {}
    rows = {}
    with open(ledger, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            rows[r["id"]] = r
    return rows


def append_row(ledger, row):
    with _write:
        torn = False
        if os.path.exists(ledger) and os.path.getsize(ledger):
            with open(ledger, "rb") as f:
                f.seek(-1, os.SEEK_END)
                torn = f.read(1) != b"\n"
        with open(ledger, "a", encoding="utf-8", newline="\n") as f:
            f.write(("\n" if torn else "") + json.dumps(row) + "\n")


def check_gap(ledger, last, now, limit=SLEEP_GAP_S):
    gap = int(now - last)
    if gap <= limit:
        return False
    append_row(ledger, {"id": f"_sleep_{int(now)}", "status": "sleep", "seconds": gap, "at": utc_now()})
    return True


def watch_sleep(ledger, stop):
    last = time.time()
    while not stop.wait(TICK_S):
        now = time.time()
        check_gap(ledger, last, now)
        last = now


def pause(seconds):
    time.sleep(seconds)


def kill_tree(proc):
    """Kill the job and everything it started: a browser left behind would collide with the next live job."""
    if os.name == "nt":
        ctypes.windll.kernel32.TerminateJobObject(proc.job_handle, 1)
        ctypes.windll.kernel32.CloseHandle(proc.job_handle)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # nothing left of the group


def start(argv):
    """Popen whose whole process tree can be killed later (a Windows job object, a process group elsewhere)."""
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", start_new_session=os.name != "nt")
    if os.name == "nt":
        kernel = ctypes.windll.kernel32
        kernel.CreateJobObjectW.restype = ctypes.c_void_p
        proc.job_handle = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
        kernel.AssignProcessToJobObject(proc.job_handle, ctypes.c_void_p(int(proc._handle)))
    return proc


def watched(job, logs, halt_on):
    """Run one attempt while reading its output. Returns (exit code or "stall"/"timeout", the line that halts)."""
    # The log first: a child started before a log that cannot be opened would run on with nobody watching it.
    log = open(os.path.join(logs, f"{job['id']}.log"), "a", encoding="utf-8") if logs else None
    try:
        proc = start(job["argv"])
    except OSError:
        if log:
            log.close()
        raise
    last, hit = [time.monotonic()], []

    def read():
        for line in proc.stdout:
            last[0] = time.monotonic()
            if log:
                log.write(line)
                log.flush()
                print(f"[{job['id']}] {line.rstrip()}", flush=True)
            if halt_on and halt_on.search(line):
                hit.append(line.strip()[:200])

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline, code = time.monotonic() + job.get("timeout_s", 3600), None
    try:
        while code is None:
            code = proc.poll()
            if code is None and job.get("stall_s") and time.monotonic() - last[0] > job["stall_s"]:
                code = "stall"
            if code is None and time.monotonic() > deadline:
                code = "timeout"
            if code is None:
                time.sleep(0.2)
    finally:
        # After every attempt, not only a stall, and on Ctrl+C: a browser left behind holds the pipe open.
        kill_tree(proc)
    proc.wait()
    reader.join(timeout=10)
    if log:
        log.close()
    return code, hit[0] if hit else None


def attempt(job, logs=None, halt_on=None):
    try:
        return watched(job, logs, halt_on)  # always: a timeout must take the whole process tree with it
    except OSError:
        return "not_started", None


def run_jobs(jobs, ledger, stop_file, reload=None, logs=None, halt_on=None, retry_dead=False):
    done, seen, said = finished(ledger), set(), set()
    while True:
        if reload:
            try:
                jobs = reload()
            except (ValueError, OSError) as error:
                # A line half written is read again after the next job; a bad line stays, so it is said, once.
                if str(error) not in said:
                    said.add(str(error))
                    print(f"jobs file not reloaded, the old list goes on: {error}", flush=True)
        job = next((j for j in jobs if j["id"] not in seen), None)
        if job is None:
            return
        seen.add(job["id"])
        state = done.get(job["id"], {}).get("status")
        if state == "started" and job.get("once"):
            append_row(ledger, {"id": job["id"], "status": "interrupted", "exit": "cut_off", "attempts": 1, "at": utc_now()})
            continue
        # a job that may run only once (a live bet) is never run again, whatever is asked
        again = retry_dead and state == "dead" and not job.get("once")
        if state and state != "started" and not again:
            continue
        if stop_file and os.path.exists(stop_file):
            return
        if job.get("pause_s"):
            pause(job["pause_s"])
            if stop_file and os.path.exists(stop_file):  # asked while the queue was waiting
                return
        if job.get("once"):
            append_row(ledger, {"id": job["id"], "status": "started", "at": utc_now()})
        began = time.time()
        tries = 1 if job.get("once") else 1 + job.get("retries", 0)
        for n in range(1, tries + 1):
            code, halt = attempt(job, logs, halt_on)
            if code == 0 or halt:
                break
        append_row(ledger, {"id": job["id"], "status": "done" if code == 0 else "dead", "exit": code, "attempts": n,
                            "seconds": int(time.time() - began), "at": utc_now()})
        if halt:
            append_row(ledger, {"id": f"_halt_{int(time.time())}", "status": "halted", "job": job["id"], "line": halt,
                                "at": utc_now()})
            return


def run(jobs_path, ledger, stop_file="", logs=None, follow=False, halt_on=None, retry_dead=False):
    jobs = load_jobs(jobs_path)
    if logs:
        os.makedirs(logs, exist_ok=True)
    if stop_file and os.path.exists(stop_file):
        return
    if not set_execution_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED):
        append_row(ledger, {"id": "_awake", "status": "awake_failed", "at": utc_now()})
    stop = threading.Event()
    threading.Thread(target=watch_sleep, args=(ledger, stop), daemon=True).start()
    try:
        run_jobs(jobs, ledger, stop_file, reload=(lambda: load_jobs(jobs_path)) if follow else None, logs=logs,
                 halt_on=re.compile(halt_on) if halt_on else None, retry_dead=retry_dead)
    finally:
        stop.set()
        set_execution_state(ES_CONTINUOUS)


def summary(jobs_path, ledger, since=""):
    jobs, done = load_jobs(jobs_path), finished(ledger)
    dead = [j["id"] for j in jobs if done.get(j["id"], {}).get("status") in ("dead", "interrupted")]
    ok = sum(1 for j in jobs if done.get(j["id"], {}).get("status") == "done")
    return {"total": len(jobs), "done": ok, "dead": len(dead), "waiting": len(jobs) - ok - len(dead), "dead_ids": dead,
            "halted": [r.get("job") for r in done.values() if r.get("status") == "halted" and r.get("at", "") >= since],
            "sleeps": sum(1 for r in done.values() if r.get("status") == "sleep")}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("jobs")
    a.add_argument("ledger")
    a.add_argument("--stop-file", default="")
    a.add_argument("--summary", action="store_true")
    a.add_argument("--logs", help="folder for one log per job; its lines are also printed with the job id")
    a.add_argument("--follow", action="store_true", help="re-read the jobs file after each job, so jobs can be added")
    a.add_argument("--halt-on", help="regex: a matching output line stops the whole queue after that job")
    a.add_argument("--retry-dead", action="store_true", help="run the dead jobs again, except those that may run only once")
    o = a.parse_args()
    since = "" if o.summary else utc_now()  # a halt of an earlier run is history, not the result of this one
    if not o.summary:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        run(o.jobs, o.ledger, o.stop_file, o.logs, o.follow, o.halt_on, o.retry_dead)
    report = summary(o.jobs, o.ledger, since)
    print(json.dumps(report))
    if not report["total"]:
        return 2  # an empty job list: nothing ran
    unfinished = report["waiting"] and not o.summary  # a stop file or a halt: the queue ran and jobs are left
    return 1 if report["dead"] or report["halted"] or unfinished else 0  # neither is a success


if __name__ == "__main__":
    sys.exit(main())
