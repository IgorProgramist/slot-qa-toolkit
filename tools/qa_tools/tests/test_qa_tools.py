"""F03 tools 3, 6, 8, 9: cards from one record, a new slot plan, a change watcher, a proofreader that needs a quote."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test_cases"))

import cards  # noqa: E402
import new_slot  # noqa: E402
import proofread  # noqa: E402
import watch  # noqa: E402

BUG = {"id": "BUG-09", "severity": "Low (word)", "title": "Title", "environment": "Env", "steps": ["one", "two"],
       "expected": "A", "actual": "B {bonuses}", "status": "seen"}


def test_a_card_holds_every_part_of_the_bug_with_numbers_filled() -> None:
    name, text = cards.card(BUG, {"bonuses": 11})

    assert name == "BUG-09 [Low] Title"
    assert all(part in text for part in ("1. one", "2. two", "A", "B 11"))
    assert "Env" not in text and "seen" not in text  # the author: steps, expected, actual and nothing else


def test_a_number_nobody_can_fill_stops_the_card() -> None:
    with pytest.raises(ValueError):
        cards.card(BUG, {})


def test_the_changes_of_a_slot_are_named_and_a_new_or_gone_slot_too() -> None:
    old = {"slot_a": {"build": "1", "lang_en": "x"}, "slot_b": {"build": "1"}}
    new = {"slot_a": {"build": "2", "lang_en": "x"}, "slot_c": {"build": "1"}}

    assert watch.changes(old, new) == ["slot_a: build 1 -> 2", "slot_b: gone", "slot_c: new"]
    assert watch.changes(old, old) == []


def test_the_real_recordings_give_a_print_of_every_slot() -> None:
    prints = watch.fingerprints()

    assert len(prints) == 12 and all(found["build"] and found["game"] for found in prints.values())


def test_a_finding_is_kept_only_when_its_quote_is_in_that_key() -> None:
    texts = {"K": "Se unen las tres calcetines."}
    answers = [{"key": "K", "quote": "las tres calcetines", "problem": "gender"},
               {"key": "K", "quote": "not there", "problem": "x"}, {"key": "Z", "quote": "las", "problem": "x"},
               {"key": "K", "quote": "", "problem": "x"}]

    kept, dropped = proofread.accept(answers, texts)

    assert [a["quote"] for a in kept] == ["las tres calcetines"] and len(dropped) == 3
    assert "K" in proofread.prompt("es", texts) and "Se unen" in proofread.prompt("es", texts)


def test_the_plan_of_one_slot_holds_only_its_jobs_and_all_three_passes(tmp_path) -> None:
    out = new_slot.plan("slot_milk", tmp_path, "2026-12-23")

    jobs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    ids = [job["id"] for job in jobs]
    assert len(ids) == len(set(ids)) and all("slot_milk" in one for one in ids)
    assert any(one.startswith("matrix_") for one in ids) and any(one.startswith("buy_") for one in ids)
    assert any(one.startswith("firefox_") for one in ids)


def test_an_unknown_slot_says_where_to_add_it(tmp_path) -> None:
    with pytest.raises(ValueError, match="slots.public.json"):
        new_slot.plan("slot_absent", tmp_path, "2026-12-23")


def test_a_quote_of_one_letter_or_a_broken_answer_is_dropped() -> None:
    kept, dropped = proofread.accept([{"key": "K", "quote": "a", "problem": "x"}, "junk", {"key": "N", "quote": "abc"}],
                                     {"K": "abc", "N": 5})

    assert kept == [] and len(dropped) == 3


def test_saving_again_keeps_the_prints_it_replaces(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(watch, "SAVED", tmp_path / "game_prints.json")
    monkeypatch.setattr(watch, "fingerprints", lambda: {"slot_a": {"build": "1"}})
    watch.main(["save"])
    monkeypatch.setattr(watch, "fingerprints", lambda: {"slot_a": {"build": "2"}})
    watch.main(["save"])

    assert json.loads((tmp_path / "game_prints.prev.json").read_text(encoding="utf-8"))["slot_a"]["build"] == "1"


def test_the_printed_queue_stops_on_429_and_a_stop_file(tmp_path, capsys) -> None:
    assert new_slot.main(["slot_milk", str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert '--halt-on "HTTP (429|403) |' in out and "--stop-file" in out
