"""T10: what the model extracted is checked by code; the model never compares and never calculates.

The extractions in these tests are SYNTHETIC (written by hand to exercise the checks); they say nothing about how well a
model extracts. Real extractions are produced by `rules_check.extract` and saved with their header.
"""

import json
import subprocess
from pathlib import Path

import pytest

from common.verdicts import Verdict
from rules_check.extract import ExtractionError, extract
from common.config import FIXTURE_PATH
from rules_check.rules_check import load_extraction, main, run_rules_check

TEXT = (
    "PT_A: Theoretical return to player is 96%.\n"
    "PT_B: 3 Scatters award 10 free spins.\n"
    "PT_C: Maximum win is 10,000 USD per round.\n"
    "PT_D: The maximum bet is 10.0 USD.\n"
    "PT_E: Four Sheriffs pay 12 times the bet.\n"
    "PT_F: 3 Scatters award 12 free spins in the bonus."
)
CONFIG = {"rtp": 0.96, "free_spins.3": 10, "max_win": 10000.0, "bet_limits.max": 10.0, "paytable.H1.4": 12}
FACTS = [
    {"field": "rtp", "value": 0.96, "quote": "return to player is 96%"},
    {"field": "free_spins.3", "value": 10, "quote": "3 Scatters award 10 free spins"},
    {"field": "max_win", "value": 10000, "quote": "Maximum win is 10,000 USD"},
    {"field": "bet_limits.max", "value": 10.0, "quote": "maximum bet is 10.0 USD"},
    {"field": "paytable.H1.4", "value": 12, "quote": "Four Sheriffs pay 12 times"},
]


def _file(tmp_path, name, facts):
    path = tmp_path / name
    path.write_text(json.dumps({"header": {"synthetic": True}, "facts": facts}), encoding="utf-8")
    return path


def _check(tmp_path, a=FACTS, b=None, config=CONFIG):
    return run_rules_check(TEXT, _file(tmp_path, "a.json", a), _file(tmp_path, "b.json", a if b is None else b), config)


def _wrong(findings):
    return [f for f in findings if f.verdict is Verdict.MISMATCH]


def test_a_true_extraction_matches_the_config(tmp_path):
    findings = _check(tmp_path)

    assert _wrong(findings) == []
    assert {f.id for f in findings if f.verdict is Verdict.MATCH} >= set(CONFIG)


@pytest.mark.parametrize(
    "key, mutated", [("rtp", 0.94), ("free_spins.3", 12), ("bet_limits.max", 12.0), ("max_win", 10400.0), ("paytable.H1.4", 10)]
)
def test_each_of_five_seeded_config_mutations_is_found(tmp_path, key, mutated):
    findings = _check(tmp_path, config={**CONFIG, key: mutated})

    assert [f.id for f in _wrong(findings)] == [key]


def test_an_invented_value_is_rejected_and_never_reaches_the_comparison(tmp_path):
    invented = [{"field": "max_win", "value": 25000, "quote": "Maximum win is 10,000 USD"}]

    findings = _check(tmp_path, a=invented)

    rejected = [f for f in _wrong(findings)]
    assert [f.id for f in rejected] == ["quote A max_win", "quote B max_win"]
    assert "not in its quote" in rejected[0].note
    assert {f.id: f.verdict for f in findings}["max_win"] is Verdict.NOT_STATED


def test_two_extractions_that_disagree_are_reported_and_not_compared(tmp_path):
    other = [{"field": "free_spins.3", "value": 12, "quote": "3 Scatters award 12 free spins"}]

    findings = _check(tmp_path, a=[FACTS[1]], b=other)

    by_id = {f.id: f for f in findings}
    assert by_id["extractions free_spins.3"].verdict is Verdict.MISMATCH
    assert "disagree" in by_id["extractions free_spins.3"].note
    assert by_id["free_spins.3"].verdict is Verdict.NOT_OBSERVED
    assert "disagree" in by_id["free_spins.3"].note


def test_a_fact_only_one_extraction_found_is_not_compared_with_the_config(tmp_path):
    """Review finding 5: one model's answer alone never becomes a match."""
    findings = _check(tmp_path, a=[FACTS[0]], b=[])

    by_id = {f.id: f for f in findings}
    assert by_id["rtp"].verdict is Verdict.NOT_OBSERVED and "extraction A only" in by_id["rtp"].note
    assert not [f for f in findings if f.verdict is Verdict.MATCH]


def test_a_number_the_client_filled_in_from_the_config_is_marked_placement_only(tmp_path):
    """Review finding 4: such a match cannot show a wrong value, only a number used in the right sentence."""
    template = TEXT.replace("3 Scatters award 10 free spins", "3 Scatters award {fs3} free spins")
    a, b = _file(tmp_path, "a.json", FACTS), _file(tmp_path, "b.json", FACTS)

    by_id = {f.id: f for f in run_rules_check(TEXT, a, b, CONFIG, template=template)}

    assert by_id["free_spins.3"].verdict is Verdict.MATCH
    assert "placement only" in by_id["free_spins.3"].note
    assert "placement" not in by_id["rtp"].note


def test_unknown_values_are_dropped_and_a_missing_quote_is_refused(tmp_path):
    assert load_extraction(_file(tmp_path, "u.json", [{"field": "rtp", "value": "UNKNOWN", "quote": "x"}])) == []
    with pytest.raises(ExtractionError):
        load_extraction(_file(tmp_path, "bad.json", [{"field": "rtp", "value": 1}]))


def _claude(monkeypatch, stdout: str, code: int = 0):
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, code, stdout, "")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_extract_sends_the_prompt_and_text_and_saves_a_header(tmp_path, monkeypatch):
    prompt = tmp_path / "prompt.md"
    prompt.write_text("Fields: {fields}", encoding="utf-8")
    answer = '```json\n{"facts": [{"field": "rtp", "value": 0.96, "quote": "return to player is 96%"}]}\n```'
    calls = _claude(monkeypatch, json.dumps({"is_error": False, "result": answer}))
    out = tmp_path / "out.json"

    extract(prompt, TEXT, ["rtp"], out, model="haiku")

    sent = calls[0][1]["input"]
    assert "Fields: rtp" in sent and "PT_A:" in sent
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["header"]["model"] == "haiku" and len(saved["header"]["prompt_sha256"]) == 64
    assert [f.field for f in load_extraction(out)] == ["rtp"]


@pytest.mark.parametrize(
    "stdout",
    [json.dumps({"is_error": True, "result": "Failed to authenticate"}), "not json", json.dumps({"result": "no facts"})],
)
def test_a_failed_model_call_is_a_named_error_and_writes_nothing(tmp_path, monkeypatch, stdout):
    prompt = tmp_path / "prompt.md"
    prompt.write_text("p", encoding="utf-8")
    _claude(monkeypatch, stdout, code=1)
    out = tmp_path / "out.json"

    with pytest.raises(ExtractionError):
        extract(prompt, TEXT, [], out)

    assert not out.exists()


def test_the_cli_renders_checks_and_writes_a_report(tmp_path):
    """Review finding 3: the chain has a caller, not only tests."""
    lang = tmp_path / "lang.json"
    lang.write_text(json.dumps({"PT_FS_1": "3 Scatters award {fs3} free spins, 4 Scatters award {fs4}.", "PT_X": "no"}), encoding="utf-8")
    facts = [{"field": "free_spins.3", "value": 10, "quote": "3 Scatters award 10 free spins"}]
    a, b, out = _file(tmp_path, "a.json", facts), _file(tmp_path, "b.json", facts), tmp_path / "report.html"

    code = main([str(lang), str(FIXTURE_PATH), str(a), str(b), "slot_milk", str(out)])

    report = out.read_text(encoding="utf-8")
    assert code == 0
    assert "free_spins.3" in report and "placement only" in report


def test_the_cli_names_a_missing_initial_state(tmp_path, capsys):
    frames = tmp_path / "frames.jsonl"
    frames.write_text(Path(FIXTURE_PATH).read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    lang, a = _file(tmp_path, "lang.json", []), _file(tmp_path, "a.json", [])

    assert main([str(lang), str(frames), str(a), str(a), "slot_milk", str(tmp_path / "r.html")]) == 2
    assert "initial_state" in capsys.readouterr().err
