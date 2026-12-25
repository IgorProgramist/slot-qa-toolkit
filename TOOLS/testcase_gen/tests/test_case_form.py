"""The form of every generated case, by the rules of the qa-write-test-cases skill: a title that states a behaviour,
one action per step, an observable result for every step, one fact per result, preconditions as a list."""

from __future__ import annotations

import re
from decimal import Decimal
from types import SimpleNamespace

import pytest

from testcase_gen import generate
from testcase_gen.tests.test_slot_cases import GOLDEN, cases

FILLER = re.compile(r"^(Перевірити|Переконатися|Перевірка|Тест)")
SECOND_VERB = re.compile(r"(\b(та|і|й)|,|;)\s+(потім\s+)?(натисн|записа|відкри|купи|зроби|перевір|порахува|порівня|дочека|увімкн|вимкн|вибра|повернут|зіграт|отрима)")


def test_a_mechanic_case_whose_rules_key_is_missing_is_named(capsys) -> None:
    rows: list = []
    config = SimpleNamespace(bet_default=Decimal("0.5"), ante={}, currency="USD", max_multiplier=Decimal(1000), free_spins={}, retrigger={}, buy={})

    generate._rule_cases("slot_milk", {}, config, lambda *a, **k: rows.append(a))

    assert not rows and "the rules hold no key" in capsys.readouterr().err


@pytest.mark.parametrize("slot", GOLDEN)
def test_every_case_has_its_own_title_that_names_a_behaviour(slot) -> None:
    titles = [case["title"] for case in cases(slot)]
    assert all(title and not FILLER.match(title) and not title.endswith(".") for title in titles)
    assert len(set(titles)) == len(titles), sorted(t for t in set(titles) if titles.count(t) > 1)


@pytest.mark.parametrize("slot", GOLDEN)
def test_every_step_is_one_action_with_its_own_observable_result(slot) -> None:
    for case in cases(slot):
        actions, results = case["steps"].split("\n"), case["step_expected"].split("\n\n")
        assert len(actions) == len(results) and all(a.strip() for a in actions) and all(r.strip() for r in results), case["key"]
        assert not [a for a in actions if SECOND_VERB.search(a)], (case["key"], actions)
        assert not [r for r in results if ";" in r], (case["key"], results)
        assert results[-1] == case["expected_exact"], case["key"]


@pytest.mark.parametrize("slot", GOLDEN)
def test_preconditions_are_a_list_and_no_text_has_the_comma_before_and(slot) -> None:
    for case in cases(slot):
        assert case["precondition"].split("\n")[0].startswith("Демо слота відкрите"), case["key"]
        words = " ".join(case[name] for name in ("title", "steps", "step_expected", "precondition"))
        assert ", і " not in words and "{" not in words, (case["key"], words)


def test_the_words_of_the_lighthouse_and_santa_cases_do_not_reach_their_twin_games() -> None:
    def words(slot: str) -> str:
        return " ".join(c["title"] + c["steps"] + c["step_expected"] for c in cases(slot) if c["requirement_source"].startswith("lang_en.json "))

    assert "шкарпет" not in words("slot_sekhmets_jugs").lower() and "Santa" not in words("slot_sekhmets_jugs")
    assert not [word for word in ("STORM SPINS", "Lighthouse", "Oil", "Tide", "Chest", "Lens") if word in words("slot_glifo")]
