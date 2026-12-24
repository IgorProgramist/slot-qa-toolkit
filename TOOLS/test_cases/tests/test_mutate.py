"""The planted-error table: an error is caught, a blind spot is counted as missed, a dirty slot is not counted."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_grammar_known  # noqa: E402
import check_lang_keys  # noqa: E402
import mutate  # noqa: E402
from kit import Slot  # noqa: E402


def slot_with_texts(base: Path, name: str, translation: dict) -> Slot:
    folder = base / "05_TESTING" / "real_samples" / "lang" / name
    folder.mkdir(parents=True)
    (folder / "lang_en.json").write_text(json.dumps({"A": "one", "B": "two"}), encoding="utf-8")
    (folder / "lang_es.json").write_text(json.dumps(translation), encoding="utf-8")
    return Slot(name, base)


def plant(change, check) -> mutate.Plant:
    return mutate.Plant("planted", check, change)


def test_a_planted_error_the_check_sees_is_caught_and_the_file_is_restored(tmp_path) -> None:
    slot = slot_with_texts(tmp_path, "slot_a", {"A": "uno", "B": "dos"})
    path = tmp_path / "05_TESTING" / "real_samples" / "lang" / "slot_a" / "lang_es.json"
    before = path.read_bytes()
    rows = mutate.run([plant(mutate.drop_key, check_lang_keys.check)], [slot])
    assert rows == [{"what": "planted", "tried": 1, "caught": 1, "missed_in": ""}]
    assert path.read_bytes() == before


def test_a_blind_spot_is_reported_with_the_slot(tmp_path) -> None:
    slot = slot_with_texts(tmp_path, "slot_a", {"A": "uno", "B": "dos"})
    rows = mutate.run([plant(mutate.new_slip, check_grammar_known.check)], [slot])
    assert rows == [{"what": "planted", "tried": 1, "caught": 0, "missed_in": "slot_a"}]


def test_a_slot_that_already_fails_is_not_counted(tmp_path) -> None:
    slot = slot_with_texts(tmp_path, "slot_a", {"A": "uno"})
    rows = mutate.run([plant(mutate.drop_key, check_lang_keys.check)], [slot])
    assert rows == [{"what": "planted", "tried": 0, "caught": 0, "missed_in": ""}]


def test_the_table_says_how_many_were_caught() -> None:
    text = mutate.table([{"what": "a", "tried": 2, "caught": 2, "missed_in": ""},
                         {"what": "b", "tried": 1, "caught": 0, "missed_in": "slot_a"}])
    assert "спіймано 2 з 3" in text and "| b | 0 з 1 | slot_a |" in text


def test_a_pays_as_length_is_spoiled_too(tmp_path) -> None:
    folder = tmp_path / "05_TESTING" / "real_samples" / "lang" / "slot_a"
    folder.mkdir(parents=True)
    (folder / "lang_en.json").write_text(json.dumps({"R": "Wild pays as Bottle for 4."}), encoding="utf-8")
    [(path, text)] = mutate.pays_from_other(Slot("slot_a", tmp_path)).items()
    assert path.name == "lang_en.json" and "for 9" in json.loads(text)["R"]
