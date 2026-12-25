"""The check of the round 4 fixes: what they broke, and lines of the sent files that did not hold."""

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import run_slice
from common.verdicts import Verdict
from fair_check.fair import check_fairness
from locale_check.check import check_locale
from quote_verify.verify import ExtractedFact, verify_quotes

BASE = Path(__file__).resolve().parents[2]
REPORTS = BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "reports"


def test_a_recording_that_holds_no_spin_is_not_a_failed_check(tmp_path, capsys) -> None:
    source = BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence" / "slot_milk" / "2026-12-22_inventory" / "frames.jsonl"
    assert run_slice.main([str(source), "slot_milk", str(tmp_path)]) == 2  # 2: nothing to check, 1 stays for a failure
    assert "nothing was checked" in capsys.readouterr().err


@pytest.mark.parametrize("source, quote", [("Symbols 1,2,3 pay the most.", "2,3 pay the"), ("Reels 1,2,3,4,5 pay.", "3,4,5 pay.")])
def test_a_piece_of_a_list_of_numbers_is_in_the_text(source, quote) -> None:
    [found] = verify_quotes(source, [ExtractedFact("f", "", quote)])
    assert "not in the text" not in found.note


@pytest.mark.parametrize("source, quote", [("The win is 5,000 bets.", "000 bets."), ("It costs 1,20 coins each.", "20 coins each")])
def test_a_quote_cut_inside_a_written_number_is_still_refused(source, quote) -> None:
    [found] = verify_quotes(source, [ExtractedFact("f", "", quote)])
    assert "not in the text" in found.note


@pytest.mark.parametrize("english, translated", [
    ("4 × (2 + 5) = 28", "4 հատ $ × (2 + 5) = 28"),
    ("3 times more often", "3 рази частіше"),
    ("Wins 2 times the bet.", "Виграш у 2 рази ставки."),
    ("RTP is 96%.", "RTP становить 96 відсотків."),
    ("RTP is 96%.", "El RTP es 96 por ciento."),
    ("Up to 5x the bet.", "До 5х ставки."),
])
def test_the_same_unit_written_another_way_is_no_difference(english, translated) -> None:
    assert [i.kind for i in check_locale({"k": english}, {"k": translated}, "uk") if i.kind == "numbers"] == []


def test_a_cashout_that_names_the_next_hash_does_not_fail_a_true_seed() -> None:
    def exchange(event, data):
        return SimpleNamespace(request=SimpleNamespace(event=event), ack=SimpleNamespace(seq=1, data=[{"data": data}]))

    used = hashlib.sha256(b"seed").hexdigest()
    exchanges = [
        exchange("spin", {"round": {"state": []}, "fair": {"serverSeedHash": "a" * 64, "nonce": 1, "clientSeed": "c"},
                          "gamble": {"cashoutId": "C1", "serverSeedHash": used}}),
        exchange("gamble_cashout", {"cashoutId": "C1", "serverSeed": "seed", "serverSeedHash": "f" * 64}),
    ]
    found = {f.id: f for f in check_fairness(exchanges)}
    assert found["FAIR revealed seed"].verdict is Verdict.MATCH


def test_the_report_counts_its_bugs_the_same_everywhere() -> None:
    content = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))
    assert len(content["bugs"]) == 24
    words = re.findall(r"([а-яіїє']+надцять|[а-яіїє']+дцять) баг", json.dumps(content, ensure_ascii=False))
    assert set(words) <= {"дев'ятнадцять"}  # the count of bugs, the same as the list above


def test_bug_03_shows_the_other_wrong_words_too() -> None:
    bugs = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))["bugs"]
    [bug] = [b for b in bugs if b["id"] == "BUG-03"]
    assert len(bug["images"]) == 2


@pytest.mark.parametrize("line", ["¿Cómo jugar?", "11 запитів файлів .avif"])
def test_the_pipeline_page_words_the_bugs_as_the_report_does(line) -> None:
    assert line in (REPORTS / "QA_pipeline.html").read_text(encoding="utf-8")
