"""One run of a game through Charles: started without a window, optionally throttled, the session kept as HAR.

    py -3.14 -I -X utf8 tools/charles/charles_session.py --page-url <slot page> --out <dir> [--preset 3G] [--spins 1]

Uses a copy of the saved Charles settings (web interface with anonymous access, SSL proxying of *:443). Writes
charles.har with secrets cut out, charles_summary.json and the capture in run/. The Windows proxy is not touched.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from common.redact import redact  # noqa: E402

CHARLES = Path(r"C:\Program Files\Charles\Charles.exe")
SAVED = Path(os.environ.get("APPDATA", "")) / "Charles" / "charles.config"
PROXY = "http://127.0.0.1:8888"


def _get(path: str) -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY}))
    with opener.open(f"http://control.charles/{path}", timeout=30) as answer:
        return answer.read().decode("utf-8", errors="replace")


def wait_ready(get: Callable[[str], str], tries: int = 40, sleep: Callable[[float], None] = time.sleep) -> None:
    """The control page answers before the settings are read: only its menu says that they are."""
    for _ in range(tries):
        sleep(1)
        try:
            if "throttling/" in get(""):
                return
        except OSError:
            continue
    raise RuntimeError("Charles did not open its Web Interface menu: is it enabled with anonymous access?")


def _start(config: Path) -> Callable[[], None]:
    process = subprocess.Popen([str(CHARLES), "-headless", "-config", str(config)], cwd=CHARLES.parent)
    try:
        wait_ready(_get)
    except RuntimeError:
        process.kill()
        raise

    def stop() -> None:
        try:
            _get("quit")
            process.wait(timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()  # the process started here, nothing else

    return stop


def _play(argv: list[str]) -> int:
    return subprocess.run(["node", str(TOOLS / "ws_capture" / "capture.mjs"), *argv], timeout=900).returncode


SECRET_NAME = re.compile(r"cookie|authorization|token$|secret$|^session|api[-_]?key|uuid|^sid$", re.I)


def scrub(node: object, in_cookies: bool = False) -> object:
    """HAR keeps headers, cookies and query items as name/value pairs, which text rules do not see."""
    if isinstance(node, list):
        return [scrub(item, in_cookies) for item in node]
    if not isinstance(node, dict):
        return node
    clean = {key: scrub(value, key == "cookies") for key, value in node.items()}
    if "value" in clean and (in_cookies or SECRET_NAME.search(str(clean.get("name", "")))):
        clean["value"] = "R"
    return clean


def summarize(har: dict, preset: str | None) -> dict:
    entries = har["log"]["entries"]
    return {
        "preset": preset,
        "requests": len(entries),
        "bytes": sum(max(e["response"].get("content", {}).get("size", 0), 0) for e in entries),
        "failed": [f"{e['response']['status']} {e['request']['url']}" for e in entries
                   if e["response"]["status"] >= 400 or e["response"]["status"] == 0],  # 0: the network cut it
        # A WebSocket (101) lasts as long as the game is open: its time is not a slow answer.
        "slowest_ms": [[round(e.get("time", 0)), e["request"]["url"]]
                       for e in sorted(entries, key=lambda e: -e.get("time", 0)) if e["response"]["status"] != 101][:5],
    }


def run(url: str, out: Path, *, preset: str | None = None, spins: int = 1, config: Path = SAVED,
        get: Callable[[str], str] = _get, play: Callable[[list[str]], int] = _play,
        start: Callable[[Path], Callable[[], None]] = _start) -> int:
    if not config.is_file():
        print("no saved Charles settings: open Charles once, enable Proxy > Web Interface Settings (anonymous access) "
              "and SSL Proxying of *:443, then close it", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    copy = out / "charles.config"
    # The owner's settings are never written to. "433" for 443 was typed into them once: the copy listens for HTTPS.
    # Copied byte for byte, only that port changes.
    copy.write_bytes(config.read_bytes().replace(b"<port>433</port>", b"<port>443</port>"))
    stop = start(copy)
    try:
        if preset:
            get(f"throttling/activate?preset={quote(preset)}")
        get("recording/start")  # without a window Charles starts with recording stopped
        get("session/clear")
        try:
            code = play(["--page-url", url, "--out", str(out / "run"), "--proxy", PROXY, "--spins", str(spins),
                         "--wait-for-gate", "--gate-timeout-s", "240"])
        except subprocess.TimeoutExpired:
            print("the game run did not finish in time; what Charles saw is kept", file=sys.stderr)
            code = 7
        har = json.loads(get("session/export-har"))
        # Charles records the requests that control it too: they are not the game's.
        har["log"]["entries"] = [e for e in har["log"]["entries"] if "//control.charles/" not in e["request"]["url"]]
        text = redact(json.dumps(scrub(har), ensure_ascii=False))
    finally:
        stop()
        copy.unlink(missing_ok=True)
    (out / "charles.har").write_text(text, encoding="utf-8")
    summary = summarize(json.loads(text), preset)
    (out / "charles_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{summary['requests']} requests, {len(summary['failed'])} failed, {summary['bytes'] / 1e6:.1f} MB, capture exit {code}")
    return code


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="charles_session.py")
    parser.add_argument("--page-url", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preset", help="a Charles throttling preset: 3G, 4G, 512 kbps ISDN/DSL")
    parser.add_argument("--spins", type=int, default=1)
    args = parser.parse_args(argv)
    return run(args.page_url, args.out, preset=args.preset, spins=args.spins)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
