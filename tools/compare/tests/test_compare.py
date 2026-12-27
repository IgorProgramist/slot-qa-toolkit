"""T8: facts the rules text states against facts of the game config. The only verdict table of the AI check."""

from decimal import Decimal

import pytest

from common.verdicts import Verdict
from compare.compare import compare_facts


def _verdict(rules: object, config: object) -> Verdict:
    return compare_facts({"k": rules}, {"k": config})[0].verdict


@pytest.mark.parametrize(
    "rules, config",
    [(10, 10), ("10", 10), (0.2, Decimal("0.2")), ("96%", 0.96), ("5000", Decimal("5000.0")), ("Medium", "medium")],
)
def test_equal_values_match(rules, config):
    assert _verdict(rules, config) is Verdict.MATCH


def test_text_says_500_config_450_is_mismatch_and_shows_both():
    finding = compare_facts({"paytable.H1.5": 500}, {"paytable.H1.5": Decimal("450")})[0]

    assert (finding.id, finding.verdict) == ("paytable.H1.5", Verdict.MISMATCH)
    assert (finding.expected, finding.actual) == ("500", "450")


@pytest.mark.parametrize("config, verdict", [(1.0 + 1e-10, Verdict.MATCH), (1.0 + 1e-6, Verdict.MISMATCH)])
def test_tolerance_boundary(config, verdict):
    assert _verdict(1.0, config) is verdict


def test_a_word_against_a_number_is_a_mismatch_not_a_crash():
    assert _verdict("many", 10) is Verdict.MISMATCH


def test_fact_missing_in_text_is_not_stated_and_key_only_in_text_is_not_observed():
    findings = compare_facts({"gamble": 3}, {"rtp": 0.96})

    assert {f.id: f.verdict for f in findings} == {"rtp": Verdict.NOT_STATED, "gamble": Verdict.NOT_OBSERVED}
    assert "in text, absent from config" in [f.note for f in findings if f.id == "gamble"][0]


def test_findings_are_in_a_stable_order():
    findings = compare_facts({"b": 1, "a": 1}, {"c": 1, "b": 1})

    assert [f.id for f in findings] == ["a", "b", "c"]


@pytest.mark.parametrize("said, verdict", [("4 reels × 4 rows", Verdict.MATCH), ("4×4", Verdict.MATCH), ("5×3", Verdict.MISMATCH)])
def test_a_grid_is_compared_by_its_numbers(said, verdict):
    """AIX1: a reader wrote the grid in words."""
    assert compare_facts({"grid": said}, {"grid": "4x4"})[0].verdict is verdict
