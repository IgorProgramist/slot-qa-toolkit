"""What the launchers need: Python packages, Node packages, the Chromium of Playwright. Installs only what is missing.

    py -3.14 tools/launch/setup_check.py
"""

import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

WS = Path(__file__).resolve().parents[1] / "ws_capture"
# module to import -> name pip knows it by
PYTHON = {"pytest": "pytest", "hypothesis": "hypothesis", "jsonschema": "jsonschema", "pypdf": "pypdf", "PIL": "pillow",
          "rapidocr": "rapidocr", "onnxruntime": "onnxruntime"}
NPM = "npm.cmd" if sys.platform == "win32" else "npm"
NPX = "npx.cmd" if sys.platform == "win32" else "npx"


def _missing_modules() -> list[str]:
    return [package for module, package in PYTHON.items() if importlib.util.find_spec(module) is None]


def node_root(scripts: Path) -> Path:
    """The folder whose package.json lists the dependencies: node finds node_modules upwards from the scripts."""
    for folder in (scripts, *scripts.parents[:2]):
        listed = folder / "package.json"
        if listed.is_file() and "dependencies" in json.loads(listed.read_text(encoding="utf-8")):
            return folder
    return scripts


def present(what: str) -> bool:
    if what == "python packages":
        return not _missing_modules()
    if what == "npm packages":
        return any((folder / "node_modules" / "playwright").is_dir() for folder in (WS, WS.parent, WS.parents[1]))
    script = "const p=require('playwright');require('fs').accessSync(p.chromium.executablePath())"
    try:
        return subprocess.run(["node", "-e", script], cwd=WS, capture_output=True).returncode == 0
    except OSError:  # no node at all: the install step says so in words
        return False


def main(have: Callable[[str], bool] = present, run: Callable = subprocess.check_call) -> int:
    steps = {
        "python packages": lambda: run([sys.executable, "-m", "pip", "install", *(_missing_modules() or PYTHON.values())]),
        "npm packages": lambda: run([NPM, "install"], cwd=node_root(WS)),
        "chromium": lambda: run([NPX, "playwright", "install", "chromium"], cwd=node_root(WS)),
    }
    for what, install in steps.items():
        if have(what):
            print(f"{what}: є")
            continue
        print(f"{what}: бракує, ставлю", flush=True)
        try:
            install()
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"{what}: не вдалося поставити ({type(error).__name__})", file=sys.stderr)
            return 1
    print("Готово: можна запускати run_<гра>.cmd")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
