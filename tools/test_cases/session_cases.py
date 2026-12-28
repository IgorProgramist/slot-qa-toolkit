"""Two session cases of every slot, run live and judged: the connection cut during a spin, and a second window.

    py -3.14 -I -X utf8 tools/test_cases/session_cases.py <folder for the runs> [<slot> ...]

One demo spin per run. Writes <folder>/verdicts/<slot>/ui_cases.json for ui_verdicts.py and a picture per verdict under
tools/testdata/testing/test_cases/pictures/. Stops at the first HTTP 429 or 403.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.ocr import picture_reader  # noqa: E402
from common.pacing import PAUSE_S  # noqa: E402
from kit import BASE  # noqa: E402

PICTURES = "tools/testdata/testing/test_cases/pictures"
NETWORK = "reconnect|REL-8.5|network"
SECOND = "reconnect|CS-2; force_disconnect"
RUNS = {"drop": ["--drop-after-spin", "200"], "second": ["--second-window"]}


def _newest(folder: Path, pattern: str) -> Path | None:
    found = sorted(folder.rglob(pattern))
    return found[-1] if found else None


def _keep(picture: Path, base: Path, name: str) -> str:
    from PIL import Image

    target = Path(base) / PICTURES / f"{name}.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.open(picture).convert("RGB").save(target, quality=70, optimize=True)
    return f"{PICTURES}/{name}.jpg"


def rows(slot: str, runs: Path, base: Path, read: Callable[[Path], str]) -> list[dict]:
    """A verdict only for what the run really did: a cut that met no open round proves nothing."""
    found = []
    record, picture = _newest(runs / "drop" / slot, "reconnect.json"), _newest(runs / "drop" / slot, "*_round_over.png")
    if record and picture:
        data = json.loads(record.read_text(encoding="utf-8"))
        if data.get("roundOpenAtCut"):
            back = bool(data.get("reconnected"))
            found.append({"case_key": NETWORK, "status": "pass" if back else "fail", "picture": _keep(picture, base, f"{slot}_reconnect"),
                          "fact": ("зв’язок обірвано під час спіну (сокет, не мережа комп’ютера): гра перепідключилась і раунд дограв, другої ставки нема"
                                   if back else "після обриву під час спіну гра не перепідключилась")})
    window = _newest(runs / "second" / slot, "*_second_window_first.png")
    if window:
        told = bool(re.search(r"active\s*sessions", read(window), re.I))
        found.append({"case_key": SECOND, "status": "pass" if told else "fail", "picture": _keep(window, base, f"{slot}_second_window"),
                      "fact": "друге вікно тієї ж сесії: перше показує «Limit on active sessions!»" if told
                              else "друге вікно тієї ж сесії: перше вікно не показало повідомлення про сесію"})
    return found


def _read(picture: Path) -> str:
    reader = picture_reader()
    if reader is None:
        raise RuntimeError("rapidocr is not installed: the window text cannot be read")
    return " ".join(reader(picture))


def run(slot: str, runs: Path) -> bool:
    """False when the server refused: nothing more is to be run."""
    for kind, extra in RUNS.items():
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(BASE / "tools" / "run_live.py"), slot, "--spins", "1", *extra,
                               "--viewport", "1280x720", "--pause", "5", "--keep-screenshots", "--evidence", str(runs / kind)],
                              cwd=BASE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        output = done.stdout + done.stderr
        print(f"{slot} {kind}: exit {done.returncode}", flush=True)
        if re.search(r"HTTP (429|403) ", output):
            return False
        time.sleep(PAUSE_S)
    return True


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    runs = Path(argv[0]).resolve()
    names = argv[1:] or [s["slug"] for s in json.loads((BASE / "tools/ws_capture/slots.public.json").read_text(encoding="utf-8"))["slots"]]
    for slot in names:
        if not run(slot, runs):
            print("the server refused: stopped", file=sys.stderr)
            return 1
        found = rows(slot, runs, BASE, _read)
        out = runs / "verdicts" / slot
        out.mkdir(parents=True, exist_ok=True)
        (out / "ui_cases.json").write_text(json.dumps({"slot": slot, "rows": found}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(slot, [(r["case_key"].split("|")[1], r["status"]) for r in found], flush=True)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
