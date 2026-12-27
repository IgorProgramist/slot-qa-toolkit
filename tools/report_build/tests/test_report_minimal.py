import hashlib
import re
from pathlib import Path

import pytest

from common.verdicts import Finding, Verdict
from report_build.minimal import build_report

HEX64 = "0123456789abcdef" * 4


def _finding(rule: str, verdict: Verdict, note: str = "") -> Finding:
    return Finding(id=rule, verdict=verdict, expected="1", actual="2", source="spin ACK seq 36", note=note)


@pytest.fixture
def findings() -> list[Finding]:
    return [
        _finding("RJ-1", Verdict.MATCH),
        _finding("RJ-4", Verdict.MISMATCH, "win differs from bet x multiplier"),
        _finding("RJ-2", Verdict.NOT_OBSERVED, "no currency in the ACK"),
        _finding("FACT-7", Verdict.NOT_STATED),
    ]


def _html(tmp_path: Path, findings: list[Finding], artefacts: list[Path] | None = None, **kwargs) -> str:
    out = build_report("slot_milk", findings, artefacts or [], tmp_path / "out" / "report.html", **kwargs)
    return out.read_text(encoding="utf-8")


def test_report_lists_every_finding_with_verdict(tmp_path: Path, findings: list[Finding]) -> None:
    html = _html(tmp_path, findings)
    for finding in findings:
        assert finding.id in html
        assert f'data-verdict="{finding.verdict.value}"' in html
    assert len(re.findall(r'data-verdict="', html)) == len(findings)
    assert "spin ACK seq 36" in html, "every row shows its source"
    assert "win differs from bet x multiplier" in html


def test_report_returns_the_path_and_creates_the_folder(tmp_path: Path, findings: list[Finding]) -> None:
    out = build_report("slot_milk", findings, [], tmp_path / "a" / "b" / "report.html")
    assert out == tmp_path / "a" / "b" / "report.html" and out.is_file()


def test_report_lists_sha256_of_each_artefact(tmp_path: Path, findings: list[Finding]) -> None:
    first, second = tmp_path / "capture.jsonl", tmp_path / "shot.png"
    first.write_bytes(b"frames")
    second.write_bytes(b"\x89PNG")
    html = _html(tmp_path, findings, [first, second])
    for path in (first, second):
        assert path.name in html
        assert hashlib.sha256(path.read_bytes()).hexdigest() in html
    assert str(tmp_path) not in html, "only file names, never absolute paths"


def test_report_refuses_a_missing_artefact(tmp_path: Path, findings: list[Finding]) -> None:
    with pytest.raises(FileNotFoundError):
        _html(tmp_path, findings, [tmp_path / "ghost.jsonl"])


@pytest.mark.parametrize(
    "fun_mode, phrase",
    [(True, "ігрові гроші"), (None, "режим не визначено")],
)
def test_report_states_play_money_mode(tmp_path: Path, findings: list[Finding], fun_mode: bool | None, phrase: str) -> None:
    assert phrase in _html(tmp_path, findings, fun_mode=fun_mode)


def test_report_shows_which_guest_was_used_but_not_the_guest_uuid(tmp_path: Path) -> None:
    seen = [_finding("RJ-9", Verdict.MISMATCH, '{"nickname":"User344094","uuid":"' + HEX64 + '"}')]
    html = _html(tmp_path, seen)
    assert "User344094" in html and HEX64 not in html


def test_report_has_no_session_value(tmp_path: Path) -> None:
    leaky = [
        _finding("RJ-1", Verdict.MATCH, '{"session":"' + HEX64 + '"}'),
        _finding("RJ-2", Verdict.MATCH, "wss://h/s?EIO=4&session=" + HEX64),
    ]
    artefact = tmp_path / "frames.jsonl"
    artefact.write_bytes(b"x")
    html = _html(tmp_path, leaky, [artefact])
    assert HEX64 not in html
    assert hashlib.sha256(b"x").hexdigest() in html, "SHA-256 lines of artefacts are allowed"


def test_report_escapes_html_in_findings(tmp_path: Path) -> None:
    html = _html(tmp_path, [_finding("RJ-1", Verdict.MATCH, "<script>alert(1)</script>")])
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_report_is_ukrainian_and_colours_each_verdict(tmp_path: Path, findings: list[Finding]) -> None:
    html = _html(tmp_path, findings)
    assert '<html lang="uk">' in html and 'charset="utf-8"' in html
    for heading in ("Звіт перевірки слота", "Результати перевірок", "Артефакти"):
        assert heading in html
    for verdict in Verdict:
        assert f".v-{verdict.value}" in html


def test_report_says_the_config_is_not_a_par_sheet(tmp_path: Path, findings: list[Finding]) -> None:
    html = _html(tmp_path, findings)
    assert "PAR" in html and "власні дані гри" in html


def test_report_without_findings_says_so(tmp_path: Path) -> None:
    assert "Перевірок немає" in _html(tmp_path, [])


def test_report_summary_counts_each_verdict(tmp_path: Path, findings: list[Finding]) -> None:
    html = _html(tmp_path, findings)
    assert re.search(r'data-count="match">1<', html) and re.search(r'data-count="mismatch">1<', html)
    assert re.search(r'data-count="not_stated">1<', html) and re.search(r'data-count="not_observed">1<', html)


def test_a_value_that_does_not_exist_is_not_written_as_none(tmp_path: Path) -> None:
    """Reviewer D9."""
    html = _html(tmp_path, [Finding("CHAIN #2", Verdict.NOT_OBSERVED, "round_finished ACK", None, "frames", "broken")])

    assert "None" not in html and "немає даних" in html


def test_the_report_counts_the_rounds_and_warns_when_nothing_was_checked(tmp_path: Path, findings: list[Finding]) -> None:
    """Reviewer D10: a run where nothing could be judged must not read as clean."""
    nothing = [_finding("RJ-2", Verdict.NOT_OBSERVED)]

    assert "Перевірено раундів: 3" in _html(tmp_path, findings, rounds=3)
    assert "Жодне правило не перевірено" in _html(tmp_path, nothing, rounds=1)
    assert "Жодне правило не перевірено" not in _html(tmp_path, findings, rounds=3)


def test_a_partial_run_says_why_it_stopped(tmp_path: Path, findings: list[Finding]) -> None:
    html = _html(tmp_path, findings, partial=f"NO_ROUND_FINISHED: stopped session={HEX64}")

    assert "Прогін неповний" in html and "NO_ROUND_FINISHED" in html and HEX64 not in html
