"""The session data a recording holds: named, located and shown masked."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import session_facts  # noqa: E402

SEED_HASH = "ab12" * 16


def _recording(tmp_path: Path) -> Path:
    state = {"event": "initial_state", "data": {"player": {
        "uuid": "R", "nickname": "User345934", "clientSeed": "IYfTAy7zErojO946lBbT", "serverSeedHash": SEED_HASH},
        "settings": {"maxSessionSec": 600}}}
    payloads = [("in", '0{"sid":"Bv3exxxxxxxxxxxxxxxx","pingTimeout":15000}'),
                ("out", '40/slot,{"session":"R"}'),
                ("in", "43/slot,0" + json.dumps([state])),
                ("in", "3")]
    path = tmp_path / "frames.jsonl"
    path.write_text("".join(json.dumps({"seq": n, "dir": d, "url": "wss://x/socket.io/", "payload": p}) + "\n"
                            for n, (d, p) in enumerate(payloads)), encoding="utf-8")
    return path


def test_every_session_field_is_named_with_the_frame_that_carries_it(tmp_path) -> None:
    found = {fact.name: fact for fact in session_facts.facts(_recording(tmp_path))}

    assert [(found[n].seq, found[n].dir) for n in ("sid", "session", "uuid", "clientSeed", "maxSessionSec")] == [
        (0, "in"), (1, "out"), (2, "in"), (2, "in"), (2, "in")]
    assert found["maxSessionSec"].shown == "600"


def test_a_long_value_is_shown_by_its_start_and_length_only(tmp_path) -> None:
    found = {fact.name: fact for fact in session_facts.facts(_recording(tmp_path))}

    assert found["sid"].shown == "Bv3e… (20 символів)" and found["serverSeedHash"].shown == "ab12… (64 символів)"
    assert SEED_HASH not in session_facts.table(found.values())


def test_a_value_the_capture_replaced_is_said_to_be_replaced(tmp_path) -> None:
    found = {fact.name: fact for fact in session_facts.facts(_recording(tmp_path))}

    assert found["session"].shown == found["uuid"].shown == "R: замінено інструментом до запису"


def test_the_table_has_a_line_per_field(tmp_path) -> None:
    lines = session_facts.table(session_facts.facts(_recording(tmp_path))).splitlines()

    assert lines[0] == "| Поле | Кадр | Напрямок | Значення |" and len(lines) == 2 + 7
    assert "| sid | 0 | від сервера | Bv3e… (20 символів) |" in lines
