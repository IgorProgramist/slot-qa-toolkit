import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import history_check  # noqa: E402

ZONE = timezone(timedelta(hours=2))
SHOWN = """- dialog "My bets":
      - button "Bet details":
        - text: 02:43 AM —
        - button "Replay"
      - button "Bet details":
        - text: 02:40 AM ×0.7
"""


def frames(tmp_path: Path, *rounds: tuple[str, float, float]) -> Path:
    lines = []
    for ts, bet, win in rounds:
        answer = [{"event": "spin", "status": True, "data": {"bet": bet, "win": win}}]
        lines.append({"dir": "in", "ts": ts, "payload": "43/slot,1" + json.dumps(answer)})
    path = tmp_path / "frames.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")
    return path


def test_the_rows_of_the_history_are_read_newest_first() -> None:
    assert history_check.parse_rows(SHOWN) == [("02:43 AM", Decimal(0)), ("02:40 AM", Decimal("0.7"))]


def test_a_history_that_agrees_with_the_recording_has_no_difference(tmp_path) -> None:
    played = history_check.rounds(frames(tmp_path, ("2026-12-25T00:40:10Z", 0.5, 0.35), ("2026-12-25T00:43:15Z", 0.5, 0.0)), ZONE)
    assert history_check.compare(history_check.parse_rows(SHOWN), played) == []


def test_a_wrong_win_a_wrong_time_and_a_missing_row_are_each_said(tmp_path) -> None:
    played = history_check.rounds(frames(tmp_path, ("2026-12-25T00:30:00Z", 0.5, 1.0), ("2026-12-25T00:43:15Z", 0.5, 0.5),
                                         ("2026-12-25T00:44:00Z", 0.5, 0.0)), ZONE)
    found = history_check.compare(history_check.parse_rows(SHOWN), played)
    assert any("3 rounds played" in line for line in found)
    assert any("time" in line for line in found) and any("win" in line for line in found)


def test_a_24_hour_row_is_read_and_compared_on_the_24_hour_clock(tmp_path) -> None:
    shown = history_check.parse_rows("        - text: 03:02 —\n")
    assert shown == [("03:02", Decimal(0))]
    assert history_check.compare(shown, history_check.rounds(frames(tmp_path, ("2026-12-25T01:02:00Z", 0.5, 0.0)), ZONE)) == []


def test_a_round_played_after_the_window_was_read_is_not_missing_from_it(tmp_path) -> None:
    path = frames(tmp_path, ("2026-12-25T00:40:10Z", 0.5, 0.35), ("2026-12-25T00:41:20Z", 0.5, 0.0))
    until = datetime(2026, 12, 25, 0, 40, 51, tzinfo=timezone.utc)
    assert len(history_check.rounds(path, ZONE, until)) == 1


def test_a_decimal_comma_is_a_fraction_and_not_a_thousands_mark() -> None:
    assert history_check.parse_rows("        - text: 02:40 ×0,7\n") == [("02:40", Decimal("0.7"))]


def test_no_history_window_is_not_a_clean_history() -> None:
    assert history_check.compare([], []) == ["no row or no round: nothing was compared"]
