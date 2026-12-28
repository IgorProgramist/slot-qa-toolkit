"""F02 Task 3: the cases of each of the 12 slots fit that slot: its own mechanics, the names it shows, checklist ids that
exist, a key that does not move, and no case that another game's rules made."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from slot_inventory.inventory import read_initial_data
from testcase_gen import generate, rule_cases

BASE = Path(__file__).resolve().parents[3]
EVIDENCE = BASE / "tools/testdata/deployment" / "report" / "evidence"
LANG = BASE / "tools/testdata/testing" / "real_samples" / "lang"
CHECKLIST = BASE / "tools/testdata/deployment" / "report" / "reports" / "release_checklist_uk.md"
ITEMS = re.compile(r"\b(?:REL|CS|RULE|LOC)-\d+[a-z]?(?:\.\d+[a-z]?)?")

# Per slot: how many cases come from its own rules, and the bought bonuses as the game names them.
GOLDEN = {
    "slot_milk": (11, ["Standard", "Premium", "Luxury"]),
    "slot_santas_jugs": (13, ["Multi Gift", "Expand Gift", "Boost Gift", "Santa's Sack"]),
    "slot_sekhmets_jugs": (13, ["Jackal's Jug", "Lion's Jug", "Ram's Jug", "Sekhmet's Wrath"]),
    "slot_glifo_lighthouse": (14, ["STORM SPINS", "HOLD THE LIGHT"]),
    "slot_glifo": (14, ["ROOT SPINS", "GLYPH COINS"]),
    "slot_christmas_coin": (4, ["Frosty Spins", "Coin Stocking"]),
    "slot_halloween_coin": (4, ["Spooky Spins", "Coin Cauldron"]),
    "slot_joker_256_ways": (5, ["Volt Spins", "Power Coins"]),
    "slot_joker_coin2": (4, ["Joker's Gift", "Coin Vault"]),
    "slot_joker_coin": (4, ["Joker's Gift", "Coin Vault"]),
    "slot_minotaur_temple": (0, []),
    "slot_joker_777": (0, []),
}


def data_of(slot: str) -> dict:
    return read_initial_data(EVIDENCE / slot / "2026-12-22_inventory" / "frames.jsonl")


def lang_of(slot: str) -> dict:
    return json.loads((LANG / slot / "lang_en.json").read_text(encoding="utf-8-sig"))


def cases(slot: str) -> list[dict]:
    files = sorted(path.stem[5:] for path in (LANG / slot).glob("lang_*.json"))
    return generate.generate_cases(slot, data_of(slot), lang_of(slot), files)


def text(rows: list[dict]) -> str:
    return " ".join(f"{row['steps']} {row['expected_exact']}" for row in rows)


def own(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["requirement_source"].startswith("lang_en.json ")]


@pytest.mark.parametrize("slot", GOLDEN)
def test_each_slot_has_its_own_rule_cases_and_names_its_bonuses(slot) -> None:
    count, tiles = GOLDEN[slot]
    rows = cases(slot)
    buys = " ".join(row["steps"] for row in rows if row["feature"] == "buy_bonus")

    assert len(own(rows)) == count
    assert [tile for tile in tiles if f"«{tile}»" not in buys] == []


@pytest.mark.parametrize("slot", ["slot_christmas_coin", "slot_halloween_coin", "slot_joker_256_ways",
                                  "slot_joker_coin2", "slot_joker_coin"])
def test_a_coin_slot_has_no_cargo_case(slot) -> None:
    assert "Cargo" not in text(cases(slot)) and "Don Gato" not in text(cases(slot))


@pytest.mark.parametrize(("slot", "foreign"), [("slot_sekhmets_jugs", r"шкарпет|Santa|Gift"),
                                               ("slot_glifo", r"Oil|Tide|Chest|Lens|STORM|HOLD THE LIGHT|ламп|Bottle")])
def test_a_slot_of_a_family_uses_its_own_words(slot, foreign) -> None:
    assert re.findall(foreign, text(cases(slot))) == []


@pytest.mark.parametrize("slot", GOLDEN)
def test_no_case_shows_a_placeholder(slot) -> None:
    assert "{" not in text(cases(slot))
    assert ", і " not in text(cases(slot))  # the author: no comma before "і"


@pytest.mark.parametrize("slot", GOLDEN)
def test_every_cited_checklist_id_exists(slot) -> None:
    listed = set(re.findall(r"^\| (\S+) \|", CHECKLIST.read_text(encoding="utf-8"), re.MULTILINE))
    cited = {found for row in cases(slot) for found in ITEMS.findall(row["requirement_source"])}

    assert cited <= listed
    assert not [row["requirement_source"] for row in cases(slot) if re.search(r"\bD-\d", row["requirement_source"])]


@pytest.mark.parametrize("slot", GOLDEN)
def test_every_checklist_item_has_a_case_or_a_reason(slot) -> None:
    listed = set(re.findall(r"^\| ((?:REL|CS|RULE|LOC)\S+) \|", CHECKLIST.read_text(encoding="utf-8"), re.MULTILINE))
    cited = {found for row in cases(slot) for found in ITEMS.findall(row["requirement_source"])}
    reasons = generate.reasons_without_case(data_of(slot))

    assert listed - cited - set(reasons) == set()
    assert cited & set(reasons) == set() and all(reasons.values())


@pytest.mark.parametrize("slot", GOLDEN)
def test_keys_and_ids_are_unique(slot) -> None:
    rows = cases(slot)

    assert len({row["key"] for row in rows}) == len(rows) == len({row["id"] for row in rows})
    assert all(row["key"].startswith(f"{row['feature']}|") for row in rows)


def test_a_new_rule_does_not_renumber_old_cases(monkeypatch) -> None:
    before = {row["key"]: row["id"] for row in cases("slot_milk")}
    new = ("wild", "PT_WILD_LINE", "Нова назва", (("Новий крок", "Новий результат"),), "High")
    sets = dict(rule_cases.RULE_SETS)
    family, words = sets["slot_milk"]
    sets["slot_milk"] = ((new, *family), words)
    monkeypatch.setattr(generate, "RULE_SETS", sets)

    after = {row["key"]: row["id"] for row in cases("slot_milk")}

    assert len(after) == len(before) + 1 and all(after[key] == number for key, number in before.items())


def test_a_bonus_without_its_title_stops_the_slot() -> None:
    lang = {key: value for key, value in lang_of("slot_joker_coin").items() if key != "BONUS_BUY_HOLD_TITLE"}

    with pytest.raises(ValueError, match="holdwin"):
        generate.generate_cases("slot_joker_coin", data_of("slot_joker_coin"), lang)


def test_a_ways_payout_is_said_for_one_way() -> None:
    paytable = [row for row in cases("slot_joker_256_ways") if row["feature"] == "paytable" and "×" in row["expected_exact"]]

    assert paytable and all("за кожен шлях" in row["expected_exact"] for row in paytable if "самі" not in row["expected_exact"])


def test_the_symbols_without_a_paytable_row_are_named() -> None:
    notes = [row for row in cases("slot_santas_jugs") if "без рядка" in row["expected_exact"]]

    assert len(notes) == 1 and "S1" in notes[0]["expected_exact"]


def test_the_language_case_says_which_files_exist() -> None:
    [milk] = [row for row in cases("slot_milk") if row["feature"] == "localisation"]

    assert "en, es, pt, ru, uk" in milk["steps"] and "LOC-1" in milk["requirement_source"]


def test_the_connection_drop_and_an_empty_balance_under_autoplay_have_cases() -> None:
    rows = cases("slot_milk")

    assert any("мережу" in row["steps"] for row in rows if row["feature"] == "reconnect")
    assert any("балансу" in row["expected_exact"] for row in rows if row["feature"] == "autoplay")
    assert any(row["feature"] == "sound" for row in rows)
    assert any(row["feature"] == "ante" for row in cases("slot_christmas_coin"))
    assert not any(row["feature"] == "ante" for row in rows)


def test_one_list_of_window_sizes() -> None:
    [desktop] = [row for row in cases("slot_milk") if row["feature"] == "layout" and "десктоп" in row["steps"]]

    assert "1920×1080" in desktop["steps"]


def test_a_slot_without_bonuses_waits_for_none_under_autoplay() -> None:
    for slot in ("slot_joker_777", "slot_minotaur_temple"):
        steps = " ".join(row["steps"] + row["expected_exact"] for row in cases(slot) if row["feature"] == "autoplay")
        assert "бонус" not in steps and "балансу" in steps, slot


def test_an_example_of_the_rules_names_a_symbol_the_slot_has() -> None:
    assert "Bottle" not in text(cases("slot_glifo_lighthouse"))


def test_a_symbol_that_pays_anywhere_is_not_asked_for_on_a_line() -> None:
    bulls = [row for row in cases("slot_minotaur_temple") if "settings.paytable.B." in row["requirement_source"]]

    assert bulls and all("будь-де" in row["steps"] and "на одній лінії" not in row["steps"] for row in bulls)


def test_the_coin_cases_say_what_their_rules_say() -> None:
    rows = own(cases("slot_christmas_coin"))
    sweeper = next(row for row in rows if "PT_HW_FAKE_BODY" in row["requirement_source"])

    assert "особливі монети" in sweeper["expected_exact"] and "виграш символу" not in text(rows)


def expected_of(slot: str) -> str:
    return "\n".join(case["expected_exact"] + " " + case["steps"] for case in cases(slot))


def test_an_expected_result_says_only_what_its_rule_says() -> None:
    assert "шлях без Wild" not in expected_of("slot_glifo_lighthouse")
    assert "за його довжиною" in expected_of("slot_glifo_lighthouse")
    [free] = [case for case in cases("slot_milk") if "PT_FS_5" in case["requirement_source"]]
    assert "пейтейбл" not in free["expected_exact"]


def test_the_bought_items_are_named_as_the_store_names_them() -> None:
    assert "Jackal's, Lion's або Ram's Jug" in expected_of("slot_sekhmets_jugs")
    assert "Multi, Expand або Boost Gift" in expected_of("slot_santas_jugs")
