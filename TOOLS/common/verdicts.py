"""The four allowed verdicts (D-007) and the finding record every check returns."""

from dataclasses import dataclass
from enum import Enum


class Verdict(str, Enum):
    MATCH = "match"
    MISMATCH = "mismatch"
    NOT_STATED = "not_stated"
    NOT_OBSERVED = "not_observed"


@dataclass(frozen=True)
class Finding:
    id: str
    verdict: Verdict
    expected: str | None
    actual: str | None
    source: str
    note: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.verdict, Verdict):
            raise TypeError(f"verdict must be a Verdict, got {self.verdict!r}")
