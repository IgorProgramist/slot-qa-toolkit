"""T12 / TODO S3: what a number of spins can and cannot show about RTP and hit frequency. Numbers computed, not typed."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from spin_stats.stats import hit_range, main, rtp_points_halfwidth, spins_needed, std_error


def test_the_values_of_the_plan():
    assert std_error(1000, 10) == pytest.approx(0.316, abs=1e-3)
    assert rtp_points_halfwidth(100, 10) == pytest.approx(196, abs=0.5)
    assert spins_needed(10, 0.5) == 15_366_400  # the float form gives one more: the ceil must not see noise
    low, high = hit_range(1000, 0.25)
    assert round(low) == 223 and round(high) == 277


@settings(derandomize=True)
@given(n=st.integers(1, 10**6), sigma=st.floats(0.1, 100))
def test_more_spins_never_widen_the_interval(n, sigma):
    assert rtp_points_halfwidth(n * 4, sigma) == pytest.approx(rtp_points_halfwidth(n, sigma) / 2)


@pytest.mark.parametrize(("sigma", "points"), [(0, 1), (-1, 1), (10, 0), (10, -0.5)])
def test_nonsense_is_refused_not_computed(sigma, points):
    with pytest.raises(ValueError):
        spins_needed(sigma, points)


@pytest.mark.parametrize(("n", "p"), [(0, 0.5), (10, -0.1), (10, 1.5)])
def test_a_hit_range_needs_spins_and_a_probability(n, p):
    with pytest.raises(ValueError):
        hit_range(n, p)


def test_the_command_says_it_in_words(capsys):
    assert main(["--sigma", "10", "--points", "1", "--spins", "1000"]) == 0

    out = capsys.readouterr().out
    assert "3,841,600 spins" in out and "1,000 spins" in out and "RTP points" in out
