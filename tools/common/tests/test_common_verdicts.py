import dataclasses

import pytest

from common.verdicts import Finding, Verdict


def test_verdict_has_exactly_the_four_named_values() -> None:
    assert [v.value for v in Verdict] == ["match", "mismatch", "not_stated", "not_observed"]
    assert Verdict("mismatch") is Verdict.MISMATCH
    assert Verdict.MATCH == "match"


def test_unnamed_verdict_is_refused() -> None:
    with pytest.raises(ValueError):
        Verdict("pass")


def test_finding_is_frozen_with_a_default_note() -> None:
    finding = Finding(id="RJ-1", verdict=Verdict.MATCH, expected="a", actual="a", source="seq 36")
    assert finding.note == ""
    with pytest.raises(dataclasses.FrozenInstanceError):
        finding.note = "x"  # type: ignore[misc]


def test_finding_refuses_a_plain_string_verdict() -> None:
    with pytest.raises(TypeError, match="Verdict"):
        Finding(id="RJ-1", verdict="match", expected=None, actual=None, source="s")  # type: ignore[arg-type]
