"""Fourth review: a tool said match, clean or exit 0 while it had not checked, or a sent page pointed at nothing."""

import csv
import json
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import run_tests
from report_build import full
from common.evidence_scan import scan_folder
from common.verdicts import Verdict
from compare.compare import compare_facts
from config_check import missed
from fair_check.fair import check_fairness
from frame_decoder.decoder import repeated_acks
from gdd_build import build as gdd
from locale_check import all_slots
from locale_check.check import check_locale
from quote_verify.verify import ExtractedFact, verify_quotes
from rules_check import rules_check
from spin_stats import stats

BASE = Path(__file__).resolve().parents[2]
REPORTS = BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "reports"


@pytest.mark.parametrize("source, quote, value", [
    ("The maximum win is 5000 USD.", "The maximum win is 500", 500),
    ("The maximum win is 1500 bets.", "500 bets.", 500),
    ("The maximum win is 2.5 bets.", "The maximum win is 2", 2),
])
def test_a_quote_cut_inside_a_number_is_not_in_the_text(source, quote, value) -> None:
    [found] = verify_quotes(source, [ExtractedFact("max_win", value, quote)])
    assert found.verdict is Verdict.MISMATCH


def test_a_quote_ending_before_a_full_stop_is_still_in_the_text() -> None:
    [found] = verify_quotes("The maximum win is 500. Enjoy.", [ExtractedFact("max_win", 500, "The maximum win is 500")])
    assert found.verdict is Verdict.MATCH


def _exchange(event, data, seq=1):
    return SimpleNamespace(request=SimpleNamespace(event=event), ack=SimpleNamespace(seq=seq, data=[{"data": data}]))


def _spin(seed_hash, nonce):
    fair = {"serverSeedHash": seed_hash, "nonce": nonce, "clientSeed": "c"} if seed_hash else None
    return _exchange("spin", {"round": {"state": []}, **({"fair": fair} if fair else {})})


def test_a_revealed_seed_is_held_to_the_hash_announced_before_the_bets() -> None:
    import hashlib

    other = hashlib.sha256(b"other").hexdigest()
    spin = _spin("a" * 64, 1)
    spin.ack.data[0]["data"]["gamble"] = {"cashoutId": "C1", "serverSeedHash": "b" * 64}  # announced with the win
    cashout = {"cashoutId": "C1", "serverSeed": "other", "serverSeedHash": other}  # the reply cannot vouch for itself
    exchanges = [spin, _exchange("gamble_cashout", cashout)]
    found = {f.id: f for f in check_fairness(exchanges)}
    assert found["FAIR revealed seed"].verdict is Verdict.MISMATCH


def test_a_bet_without_fair_data_is_said() -> None:
    found = {f.id: f for f in check_fairness([_spin("h", 1), _spin(None, 2), _spin("h", 2)])}
    assert found["FAIR data on every bet"].verdict is Verdict.NOT_OBSERVED
    assert "1 of 3" in found["FAIR data on every bet"].actual


def test_a_second_answer_to_one_request_is_found() -> None:
    def item(direction, kind, seq):
        return SimpleNamespace(dir=direction, socket_type=kind, namespace="/slot", ack_id=7, seq=seq)

    frames = [item("out", "EVENT", 0), item("in", "ACK", 1), item("in", "ACK", 2)]
    assert [x.seq for x in repeated_acks(frames)] == [2]
    assert repeated_acks(frames[:2]) == []


def test_a_suite_in_which_nothing_passed_is_a_failure(capsys) -> None:
    outputs = iter(["5 passed", "pass 0", "1 passed 40 skipped"])
    code = run_tests.main(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, next(outputs), ""))
    out = capsys.readouterr().out
    assert code == 1 and "FAILED: node" in out and "40 skipped" in out.splitlines()[-1]


@pytest.mark.parametrize("english, spanish", [("RTP is 96%.", "El RTP es 96."), ("Win up to 5000x the bet.", "Gana hasta 5000 USD.")])
def test_a_lost_unit_is_a_number_difference(english, spanish) -> None:
    assert [i.kind for i in check_locale({"k": english}, {"k": spanish}, "es")] == ["numbers"]


def test_times_written_as_a_word_is_the_same_unit() -> None:
    assert check_locale({"k": "Both bonuses 2.25× more often"}, {"k": "Обидві фічі у 2.25 раза частіше"}, "uk") == []


def test_a_unit_written_with_a_space_is_the_same_number() -> None:
    assert check_locale({"k": "RTP is 96%, 5x."}, {"k": "El RTP es 96 %, 5×."}, "es") == []


def test_one_extraction_used_twice_is_refused(tmp_path, capsys) -> None:
    from rules_check.tests.test_rules_check import FIXTURE_PATH

    (tmp_path / "lang.json").write_text("{}", encoding="utf-8")
    a = tmp_path / "a.json"
    a.write_text("{}", encoding="utf-8")
    code = rules_check.main([str(tmp_path / "lang.json"), str(FIXTURE_PATH), str(a), str(a), "slot", str(tmp_path / "o")])
    assert code == 2 and "same extraction" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--spins", "0"], ["--points", "inf"], ["--points", "nan"]])
def test_impossible_statistics_input_is_refused(argv) -> None:
    assert stats.main(["--sigma", "10", *argv]) == 2


def test_a_hit_range_stays_inside_the_number_of_spins() -> None:
    assert stats.hit_range(10, 0.01)[0] == 0 and stats.hit_range(10, 0.99)[1] == 10


def test_a_grid_without_numbers_is_not_a_match() -> None:
    [found] = compare_facts({"grid": "four by four"}, {"grid": "unknown"})
    assert found.verdict is Verdict.NOT_OBSERVED


def test_the_order_of_reels_and_rows_counts() -> None:
    [found] = compare_facts({"grid": "4x5"}, {"grid": "5x4"})
    assert found.verdict is Verdict.MISMATCH


def test_a_bonus_with_no_recorded_end_is_not_a_zero_win() -> None:
    trigger = {"type": "freeSpinTrigger", "totalFs": 8}
    done = {"bet": 1.0, "round": {"state": [trigger, {"type": "freeSpinEnd", "amount": 5.0}]}}
    cut = {"bet": 1.0, "round": {"state": [trigger]}}
    rows = dict(gdd.bonus_seen([done, cut]))
    assert rows["Виграш бонусу в ставках"] == "5"
    assert rows["Без запису кінця"] == "1"


def test_a_sweep_of_nothing_keeps_the_old_table(tmp_path) -> None:
    (tmp_path / "e").mkdir()
    out = tmp_path / "all.csv"
    out.write_text("old", encoding="utf-8")
    code = all_slots.main(["--evidence", str(tmp_path / "e"), "--lang-root", str(tmp_path / "l"), "--out", str(out)])
    assert code == 2 and out.read_text(encoding="utf-8") == "old"


@pytest.mark.parametrize("line", ["x-api-key: 9f8e7d6c5b4a", "X-Auth-Token: 9f8e7d6c5b4a"])
def test_a_key_header_line_is_a_hit(tmp_path, line) -> None:
    (tmp_path / "console.txt").write_text(line, encoding="utf-8")
    assert scan_folder(tmp_path)


def test_an_empty_recording_is_named_and_does_not_stop_the_check(tmp_path, capsys) -> None:
    (tmp_path / "frames.jsonl").write_text("", encoding="utf-8")
    assert missed.main([str(tmp_path)]) == 2
    assert "empty" in capsys.readouterr().out


def _cited() -> list[str]:
    found = []

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and value.startswith("06_DEPLOYMENT/") and not set("*{") & set(value) and re.search(r"\.(png|jpg|jsonl|txt|json)$", value):
            found.append(value)

    walk(json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8")))
    return found


def test_every_file_the_report_cites_is_in_git() -> None:
    listed = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files", "--", "06_DEPLOYMENT"], cwd=BASE,
                            capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()
    cited = _cited()
    assert cited and [c for c in cited if c not in set(listed)] == []


@pytest.mark.parametrize("name", ["QA_pipeline.html", "ATATA_GDD_uk.html"])
def test_a_sent_page_links_only_to_files_that_are_sent(name) -> None:
    page = (REPORTS / name).read_text(encoding="utf-8")
    local = [h for h in re.findall(r'href="([^"#]+)"', page) if "://" not in h] + re.findall(r"ATATA_\w+\.(?:html|pdf)", page)
    assert [h for h in local if Path(h).name not in {"ATATA_QA_report_uk.pdf", "ATATA_GDD_uk.html"}] == []


def _tracked() -> set[str]:
    return set(subprocess.run(["git", "-c", "core.quotepath=false", "ls-files", "--", "06_DEPLOYMENT"], cwd=BASE,
                              capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines())


def test_every_picture_of_the_gdd_is_in_git() -> None:
    evidence = BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence"
    content = json.loads(gdd.CONTENT.read_text(encoding="utf-8"))
    used = [gdd.pick(evidence / slot, pattern).relative_to(BASE).as_posix()
            for slot, text in content["slots"].items() for pattern, _ in text.get("images", [])]
    tracked = _tracked()
    assert used and [u for u in used if u not in tracked] == []


def test_every_recording_with_a_bet_is_in_git() -> None:
    from report_build.full import _spins

    tracked = _tracked()
    runs = [p for p in (BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence").glob("*/*/frames.jsonl")
            if p.stat().st_size and _spins(p)]
    assert runs and [p.relative_to(BASE).as_posix() for p in runs if p.relative_to(BASE).as_posix() not in tracked] == []


def test_a_broken_recording_is_not_a_difference(tmp_path, capsys) -> None:
    (tmp_path / "frames.jsonl").write_text("{not json\n", encoding="utf-8")
    assert missed.main([str(tmp_path)]) == 2
    assert "cannot be read" in capsys.readouterr().out


@pytest.mark.parametrize("line", ['{"token":123456789012}', '{"sessionId": 98765432101}', '{\\"session\\":9876543210}'])
def test_a_secret_written_as_a_number_is_a_hit(tmp_path, line) -> None:
    (tmp_path / "console.txt").write_text(line, encoding="utf-8")
    assert scan_folder(tmp_path)


@pytest.mark.parametrize("line", ['{"maxSessionSec": 86400000}', '{"token": 0}', '{"nonce": 123456789012}'])
def test_an_ordinary_number_is_not_a_hit(tmp_path, line) -> None:
    (tmp_path / "console.txt").write_text(line, encoding="utf-8")
    assert scan_folder(tmp_path) == []


def test_a_suite_without_a_count_line_is_not_green(capsys) -> None:
    code = run_tests.main(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, "ok\n", ""))
    assert code == 1


def test_bug_10_shows_both_games_it_names() -> None:
    bugs = json.loads((REPORTS / "report_content.json").read_text(encoding="utf-8"))["bugs"]
    [bug] = [b for b in bugs if b["id"] == "BUG-10"]
    assert any("joker_777" in image for image in bug["images"])


SLOTS = sorted(p.name for p in (BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence").iterdir() if p.is_dir())


@pytest.mark.parametrize("slot", SLOTS)
def test_no_generated_case_holds_an_unknown_value(slot) -> None:
    from inventory import read_initial_data
    from testcase_gen.generate import generate_cases

    runs = sorted((BASE / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence" / slot).glob("*/frames.jsonl"))
    data = next(found for path in reversed(runs) if path.stat().st_size and (found := read_initial_data(path)))
    lang = BASE / "05_TESTING" / "real_samples" / "lang" / slot / "lang_en.json"
    rows = generate_cases(slot, data, json.loads(lang.read_text(encoding="utf-8")))
    text = json.dumps(rows, ensure_ascii=False)
    assert rows and "+?" not in text and " ? " not in text and not re.search(r"(?<![\d.])0 (ліні|бараб)", text)


def test_a_secret_in_the_gdd_page_stops_the_build(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(gdd, "OUT", tmp_path / "gdd.html")
    monkeypatch.setattr(gdd, "write_rules_csv", lambda content, out: out)  # the build must not touch the repository here
    monkeypatch.setattr(gdd, "render", lambda records, content: "x-api-key: 9f8e7d6c5b4a")
    assert gdd.main() == 3
    assert not (tmp_path / "gdd.html").exists()


def test_the_pipeline_page_tells_the_overpay_as_the_recordings_do() -> None:
    evidence = REPORTS.parent / "evidence" / "slot_glifo_lighthouse"
    stats = full._bonus_stats([p for p in sorted(evidence.glob("*/frames.jsonl")) if p.stat().st_size and full._spins(p)])
    page = (REPORTS / "QA_pipeline.html").read_text(encoding="utf-8")
    for said in (f"{stats['wins_bad']} з {stats['wins']} виграшів", f"{stats['overpaid']} USD при ставці"):
        assert re.search(rf"(?<![\d.]){re.escape(said)}", page), said


def test_an_unchanged_rules_file_is_not_written_again(tmp_path) -> None:
    content = {"slots": {"slot_x": {"main_rules": [["Wild", "doubles"]]}}}
    out = tmp_path / "main_rules.csv"
    gdd.write_rules_csv(content, out)
    os.utime(out, (1, 1))

    gdd.write_rules_csv(content, out)

    assert out.stat().st_mtime == 1 and "doubles" in out.read_text(encoding="utf-8-sig")
