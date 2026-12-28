"""T7: the model's quote must be in the rules text and hold the number it claims. Cases: tools/testdata/testing/quote_verify_cases.md."""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from common.verdicts import Verdict
from quote_verify.verify import ExtractedFact, normalise, normalise_number, verify_quotes

SOURCE = "Maximum win is 5,000× the total bet.\nThree  scatters award 10 free spins — retrigger is possible."


def _one(quote: str, value: str | float = 10, locale: str = "en"):
    return verify_quotes(SOURCE, [ExtractedFact("f", value, quote, locale)])[0]


@pytest.mark.parametrize(
    "quote, value",
    [
        ("Maximum win is 5,000× the total bet.", 5000),
        ("Three scatters award 10 free spins", 10),
        ("10 free spins - retrigger is possible", 10),
        ("MAXIMUM WIN IS 5,000× THE TOTAL BET", 5000),
        ("Maximum win is 5,000x the total bet", 5000),
    ],
    ids=["exact", "whitespace_nbsp", "dash_variant", "case", "times_sign_equals_x"],
)
def test_a_real_quote_with_its_number_is_accepted(quote, value):
    assert _one(quote, value).verdict is Verdict.MATCH


@pytest.mark.parametrize(
    "quote, value, reason",
    [
        ("The cap is 5000 times the bet", 5000, "not in the text"),
        ("Maximum win is 5,000× the total…", 5000, "cut with an ellipsis"),
        ("5,000", 5000, "shorter than 8"),
        ("Maximum win is 5,000× the total bet.", 500, "not in its quote"),
    ],
    ids=["paraphrase", "ellipsis", "too_short", "value_not_in_quote"],
)
def test_a_bad_quote_or_value_is_rejected_with_the_reason(quote, value, reason):
    finding = _one(quote, value)

    assert finding.verdict is Verdict.MISMATCH
    assert reason in finding.note


def test_a_word_value_must_stand_in_its_quote():
    assert _one("retrigger is possible", "possible").verdict is Verdict.MATCH
    assert _one("retrigger is possible", "impossible").verdict is Verdict.MISMATCH


def test_a_percent_in_the_quote_supports_the_fraction():
    source = "The return to player is 96% over time."
    facts = [ExtractedFact("rtp", value, "return to player is 96%") for value in (0.96, 96, 0.95)]

    assert [f.verdict for f in verify_quotes(source, facts)] == [Verdict.MATCH, Verdict.MATCH, Verdict.MISMATCH]


@pytest.mark.parametrize(
    "text, locale, value",
    [
        ("5,000", "en", 5000.0),
        ("5.5", "en", 5.5),
        ("5.000", "de", 5000.0),
        ("5,5", "uk", 5.5),
        ("1 000,50", "de", 1000.5),
        ("1 000,50", "uk", 1000.5),
        ("1,000.50", "en", 1000.5),
        ("1,5x", None, 1.5),
        ("1000.50", None, 1000.5),
        ("5,000", None, None),
        ("5.000", None, None),
        ("abc", "en", None),
    ],
)
def test_normalise_number(text, locale, value):
    assert normalise_number(text, locale) == value


def test_normalise_maps_the_typographic_characters():
    assert normalise("“Win” – 2×\u00a0BET…") == '"win" - 2x bet...'


@settings(deadline=None, derandomize=True)
@given(start=st.integers(0, len(SOURCE) - 9), length=st.integers(8, 40))
def test_any_piece_of_the_source_is_found(start, length):
    piece = SOURCE[start : start + length]
    assume(len(normalise(piece)) >= 8)
    # A piece that cuts a number in two is not a quote of the text.
    for cut in (start, start + length):
        assume(not (0 < cut < len(SOURCE) and SOURCE[cut - 1].isdigit() and SOURCE[cut].isdigit()))
        assume(not (1 < cut < len(SOURCE) and SOURCE[cut - 1] in ".," and SOURCE[cut - 2].isdigit() and SOURCE[cut].isdigit()))
        assume(not (0 < cut < len(SOURCE) - 1 and SOURCE[cut] in ".," and SOURCE[cut - 1].isdigit() and SOURCE[cut + 1].isdigit()))

    finding = verify_quotes(SOURCE, [ExtractedFact("f", "", piece)])[0]

    assert "not in the text" not in finding.note


# Review finding 0: the number must belong to the field, not merely stand somewhere in the quote.
MILK = "3 Scatters on three different reels start 10 free spins; 4 Scatters, one on each reel, start 15."
PARALLEL = "3 or 4 Storm start STORM SPINS: 8 or 12 free spins with multiplier wilds."
SLASHED = "During STORM SPINS 2 / 3 / 4 Storm add +3 / +5 / +8 spins. There is no limit on retriggers."


@pytest.mark.parametrize(
    "quote, field, value",
    [
        (MILK, "free_spins.3", 10),
        (MILK, "free_spins.4", 15),
        (PARALLEL, "free_spins.3", 8),
        (PARALLEL, "free_spins.4", 12),
        (SLASHED, "retrigger.2", 3),
        (SLASHED, "retrigger.4", 8),
        ("Four Sheriffs pay 12 times the bet.", "paytable.H1.4", 12),
        ("Wins pay on 24 fixed paylines.", "lines", 24),
        ("Pay 256 ways from left to right.", "ways", 256),
        ("The maximum win is 1000× bet per round.", "max_multiplier", 1000),
        ("Theoretical return to player is 96%.", "rtp", 0.96),
        ("Multi Gift — 25× the bet. Bonus with multiplier cells.", "buy.buy_S1", 25),
        ("STORM SPINS costs 15 × bet: the start spin has exactly 3 Storm.", "buy.bonus", 15),
        ("The maximum bet is 10.0 USD.", "bet_limits.max", 10.0),
    ],
)
def test_a_number_bound_to_its_field_is_accepted(quote, field, value):
    finding = verify_quotes(quote, [ExtractedFact(field, value, quote)])[0]

    assert finding.verdict is Verdict.MATCH, finding.note


@pytest.mark.parametrize(
    "quote, field, value",
    [
        ("3 Scatters award 10 free spins", "free_spins.4", 10),
        (MILK, "free_spins.3", 15),
        (MILK, "free_spins.4", 10),
        (PARALLEL, "free_spins.3", 12),
        (SLASHED, "retrigger.2", 5),
        ("3 Scatters award 10 free spins", "free_spins.3", 3),
        ("Four Sheriffs pay 12 times the bet.", "paytable.H1.3", 12),
        ("Wins pay on 24 fixed paylines.", "ways", 24),
        ("The maximum bet is 10.0 USD.", "bet_limits.min", 10.0),
        ("The grid has 1000 cells and no cap here.", "max_multiplier", 1000),
        ("STORM SPINS costs 15 × bet. HOLD THE LIGHT costs 30 × bet.", "buy.holdwin", 15),
        ("Buy it and get 3 respins at once.", "buy.holdwin", 3),
        ("The reels show 96 symbols in total.", "rtp", 96),
    ],
)
def test_a_number_of_another_field_is_rejected(quote, field, value):
    finding = verify_quotes(quote, [ExtractedFact(field, value, quote)])[0]

    assert finding.verdict is Verdict.MISMATCH
    assert "not bound to" in finding.note or "not in its quote" in finding.note


def test_a_boolean_is_not_a_number():
    quote = "Maximum win is 1 time the bet"

    finding = verify_quotes(quote, [ExtractedFact("max_multiplier", True, quote)])[0]

    assert finding.verdict is Verdict.MISMATCH
    assert "boolean" in finding.note


# Verification review of 2026-12-22: fields without a unit still took any number of the quote.
LIMITS = "Maximum bet is 100 and minimum bet is 0.10."
BOTH = "Return to player is 96%. The maximum win is 5000x the bet."


@pytest.mark.parametrize(
    "quote, field, value",
    [
        ("The maximum win is 1000× bet per round.", "max_win", 1000),
        (BOTH, "rtp", 5000),
        (BOTH, "max_multiplier", 96),
        (LIMITS, "bet_limits.min", 100),
        (LIMITS, "bet_limits.max", 0.10),
        ("The maximum win is 5000x bet. Minimum bet is 0.10.", "max_win", 0.10),
    ],
)
def test_a_neighbouring_limit_is_not_taken_for_the_field(quote, field, value):
    assert verify_quotes(quote, [ExtractedFact(field, value, quote)])[0].verdict is Verdict.MISMATCH


@pytest.mark.parametrize(
    "quote, field, value",
    [
        (BOTH, "rtp", 96),
        (BOTH, "max_multiplier", 5000),
        (LIMITS, "bet_limits.min", 0.10),
        (LIMITS, "bet_limits.max", 100),
        ("Maximum win is 10,000 USD per round.", "max_win", 10000),
        ("The win of a round is capped at 1000× the bet", "max_multiplier", 1000),
    ],
)
def test_each_limit_is_bound_to_the_words_before_it(quote, field, value):
    finding = verify_quotes(quote, [ExtractedFact(field, value, quote)])[0]

    assert finding.verdict is Verdict.MATCH, finding.note
