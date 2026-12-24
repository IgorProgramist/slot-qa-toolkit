"""The pause between two runs on the live site (D-023), counted from the newest captured frames file of any tool."""

from pathlib import Path

PAUSE_S = 120


def seconds_to_wait(evidence_root: Path, now: float, pause: int = PAUSE_S) -> float:
    newest = max((p.stat().st_mtime for p in Path(evidence_root).glob("*/*/frames.jsonl")), default=None)
    return 0 if newest is None else max(0, round(pause - (now - newest)))
