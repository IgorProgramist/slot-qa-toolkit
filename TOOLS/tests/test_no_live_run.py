"""A test that forgets its fake must not open the demo: one once did and bought two bonuses."""

import subprocess
import sys
from pathlib import Path

import slot_inventory.inventory as inventory

TOOLS = Path(__file__).resolve().parents[1]
LIVE = "https://atata.games/games/slot_x/play"  # guard-allow: must be refused


def _would_start(*_args, **_kwargs):
    raise AssertionError("the guard let a capture start")


def test_a_test_cannot_start_a_live_run(tmp_path, monkeypatch) -> None:
    # A guard that stops working must fail here, not open the demo: both names now mean a function that only raises.
    monkeypatch.setattr(inventory.subprocess, "run", _would_start)
    monkeypatch.setattr(inventory, "_REAL_RUN", _would_start)
    run = inventory.live_capture(inventory.Slot("slot_x", LIVE), tmp_path / "run")

    assert run.exit_code != 0 and "must not open the live demo" in run.message


def test_a_child_process_of_a_test_cannot_start_one_either(tmp_path) -> None:
    code = (f"import sys; sys.path.insert(0, {str(TOOLS)!r}); import slot_inventory.inventory as i; "
            f"i._REAL_RUN = i.subprocess.run = lambda *a, **k: sys.exit('the guard let a capture start'); "
            f"print(i.live_capture(i.Slot('slot_x', {LIVE!r}), i.Path({str(tmp_path)!r}) / 'run').message)")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=60)

    assert "must not open the live demo" in done.stdout, done.stderr
