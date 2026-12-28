"""Review d: one test per defect the five readers showed (tools/testdata/testing/review_hidden_2026-12-22.md)."""
import dataclasses
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from common.config import FIXTURE_PATH, parse_initial_state
from common.verdicts import Verdict
from conftest import load_initial_state_data
from frame_decoder.decoder import pair_acks
from locale_check.all_slots import summary
from report_build.full import _newest
from round_checker.checker import check_round
from round_checker.tests.mutants import mutate_ack, real_round
from run_bonuses import run_bonuses
from run_live import live_out_dir, run_live
from slot_inventory.inventory import CaptureRun, Slot
from tests.test_run_bonuses import PLAN, SLOT, FakeCapture


def test_a_bonus_cut_by_the_win_cap_is_not_a_lost_free_spin():
    spin, finished, config, before = real_round()

    def capped(data: dict) -> None:
        data["round"]["state"] += [{"type": "freeSpinTrigger", "positions": [1, 2, 3], "totalFs": 10}, {"type": "updateFreeSpin"}]
        data["maxWinReached"] = True

    found = {f.id: f for f in check_round(mutate_ack(spin, capped), finished, config, before)}

    assert found["RJ-6b"].verdict is Verdict.NOT_OBSERVED and "cap" in found["RJ-6b"].note


def test_an_answer_after_a_reconnect_is_not_given_to_a_request_of_the_old_connection():
    def item(direction: str, socket_type: str, ack_id):
        return SimpleNamespace(dir=direction, socket_type=socket_type, ack_id=ack_id, namespace="/slot")

    lost_spin = item("out", "EVENT", 7)
    frames = [lost_spin, item("out", "CONNECT", None), item("in", "ACK", 7)]

    assert [e.ack for e in pair_acks(frames)] == [None]


def test_free_spins_come_from_the_free_spin_bonus_wherever_it_stands():
    data = load_initial_state_data()
    games = data["game"]["settings"]["bonusGames"]
    assert games[0]["kind"] == "freeSpins"
    data["game"]["settings"]["bonusGames"] = [{"kind": "holdWin"}, *games]

    assert parse_initial_state(data).free_spins == parse_initial_state(load_initial_state_data()).free_spins != {}


def test_the_newest_recording_is_the_latest_by_time_not_by_name(tmp_path):
    def capture(name: str, ts: str) -> Path:
        path = tmp_path / name
        path.write_text(json.dumps({"seq": 0, "ts": ts, "dir": "in", "url": "wss://x", "payload": "2"}) + "\n", encoding="utf-8")
        return path

    older, newer = capture("z_live2.jsonl", "2026-12-22T10:00:00Z"), capture("a_live10.jsonl", "2026-12-22T12:00:00Z")

    assert _newest([newer, older]) == newer and _newest([older, newer]) == newer


def test_a_second_run_of_a_label_that_ends_in_a_number_stays_readable(tmp_path):
    (tmp_path / "slot_a" / "2026-12-22_spins30").mkdir(parents=True)
    (tmp_path / "slot_a" / "2026-12-22_live").mkdir()

    assert live_out_dir(tmp_path, "slot_a", "2026-12-22", "spins30").name == "2026-12-22_spins30_2"
    assert live_out_dir(tmp_path, "slot_a", "2026-12-22", "live").name == "2026-12-22_live2"


def test_a_reconnect_run_whose_round_had_already_ended_is_not_a_pass(tmp_path):
    class Ended(FakeCapture):
        def __call__(self, slot: Slot, out_dir: Path, spins: int, extra: tuple[str, ...] = ()) -> CaptureRun:
            result = super().__call__(slot, out_dir, spins, extra)
            (out_dir / "reconnect.json").write_text('{"roundOpenAtCut": false, "reconnected": true}\n', encoding="utf-8")
            return result

    lines: list[str] = []
    code = run_bonuses(SLOT, PLAN, "2026-12-22", tmp_path / "evidence", tmp_path / "videos", only=["standard"], drop_after_spin=500,
                       capture=Ended(), sleep=lambda s: None, log=lines.append)

    assert code == 1 and "NOT TESTED" in "\n".join(lines)


def test_a_run_says_its_verdict_counts_so_a_mismatch_is_not_lost_among_done_runs(tmp_path):
    def capture(slot: Slot, out_dir: Path, spins: int, extra: tuple[str, ...] = ()) -> CaptureRun:
        out_dir.mkdir(parents=True)
        (out_dir / "frames.jsonl").write_bytes(FIXTURE_PATH.read_bytes())
        return CaptureRun(0, 5, "")

    lines: list[str] = []
    assert run_live(SLOT, 1, "2026-12-22", tmp_path / "evidence", capture=capture, sleep=lambda s: None, log=lines.append) == 0

    assert any(line.startswith("verdicts: match=") and "mismatch=0" in line for line in lines)


def test_a_language_that_could_not_be_fetched_stays_in_the_table(tmp_path):
    slot = tmp_path / "slot_a"
    slot.mkdir()
    (slot / "lang_en.json").write_text('{"a": "Close"}', encoding="utf-8")
    (slot / "lang_es.json").write_text('{"a": "Cerrar"}', encoding="utf-8")

    rows = summary(tmp_path, expected=("en", "es", "hy"))

    assert [(r["language"], r.get("not fetched", 0)) for r in rows] == [("es", 0), ("hy", 1)]
