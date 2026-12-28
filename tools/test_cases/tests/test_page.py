"""F02 Task 8: the test case page says pass only for what a check or a verdict showed, and says why not otherwise."""

import csv
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import case_checks  # noqa: E402
import kit  # noqa: E402
import page  # noqa: E402
from screen_verdicts import Verdict  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[3] / "tools/testdata/testing" / "real_samples"
MILK = (SAMPLES / "frames_milk_runners_2026-12-21.jsonl").read_text(encoding="utf-8")


def _slot(tmp_path: Path, frames: str = MILK, name: str = "slot_milk") -> kit.Slot:
    run = tmp_path / "tools/testdata/deployment" / "report" / "evidence" / name / "2026-12-22_live"
    run.mkdir(parents=True)
    (run / "frames.jsonl").write_text(frames, encoding="utf-8")
    return kit.Slot(name, tmp_path)


def _case(feature: str, source: str, key: str = "") -> dict:
    return {"feature": feature, "requirement_source": source, "key": key or f"{feature}|{source}", "steps": "s",
            "expected_exact": "e", "id": "TC-X-1", "priority": "High"}


def test_a_recorded_round_makes_the_balance_case_pass_with_a_count(tmp_path) -> None:
    result = case_checks.case_status(_case("balance", "REL-1.4"), _slot(tmp_path), [])

    assert result.status == "pass" and any(char.isdigit() for char in result.fact)


def test_a_recorded_win_makes_its_paytable_case_pass_and_an_unseen_one_is_not_run(tmp_path) -> None:
    slot = _slot(tmp_path)
    wins = [w for data in kit.spin_answers(slot.recorded[0][1]) for s in kit.steps_of(data) if s.get("type") == "winInfo"
            for w in s["wins"]]
    seen = f"initial_state settings.paytable.{wins[0]['symbol']}.{wins[0]['kind']}; REL-1.1"

    assert case_checks.case_status(_case("paytable", seen), slot, []).status == "pass"
    unseen = case_checks.case_status(_case("paytable", "initial_state settings.paytable.W.5; REL-1.1"), slot, [])
    assert unseen.status == "not_run" and unseen.fact


def test_a_case_without_a_check_says_why(tmp_path) -> None:
    result = case_checks.case_status(_case("sound", "REL-6.2"), _slot(tmp_path), [])

    assert result.status == "not_run" and result.fact


def test_a_limit_case_never_passes_from_recordings(tmp_path) -> None:
    for number, source in enumerate(("initial_state betLimits.minBet; REL-1.3", "initial_state betLimits.maxBet; REL-1.3")):
        assert case_checks.case_status(_case("bet_limits", source), _slot(tmp_path / str(number)), []).status == "not_run"


def test_a_verdict_wins_over_the_default(tmp_path) -> None:
    case = _case("sound", "REL-6.2")
    verdict = Verdict("slot_milk", "sound_window", case["key"], "BUG-07", "fail", "the window has no buttons", "p.png")

    result = case_checks.case_status(case, _slot(tmp_path), [verdict])

    assert (result.status, result.fact, result.evidence) == ("fail", "the window has no buttons", "p.png")
    other = Verdict("slot_glifo", "sound_window", case["key"], "", "fail", "x", "p.png")
    assert case_checks.case_status(case, _slot(tmp_path / "b"), [other]).status == "not_run"


def test_12_tabs_even_without_recordings(tmp_path) -> None:
    html = page.render(page.collect(kit.slots(tmp_path), [], []))

    assert all(f'data-tab="{slot.name}"' in html for slot in kit.slots())
    assert "Як ми тестуємо" in html and "записів слота нема" in html


def test_recorded_text_is_escaped() -> None:
    item = {"slot": "slot_milk", "title": "<b>Milk</b>", "build": "x", "shared": [], "note": "",
            "cases": [(_case("sound", "REL-6.2") | {"steps": "<script>alert(1)</script>"},
                       kit.Result("fail", "<img src=x onerror=1>", "a.png"))], "checks": [], "checklist": {}}

    html = page.render([item])

    assert "<script>alert" not in html and "<img src=x" not in html and "&lt;script&gt;" in html


def test_a_checklist_row_of_the_wrong_width_stops_the_build(tmp_path) -> None:
    table = tmp_path / "checklist.md"
    table.write_text("| ID | Milk |\n|---|---|\n| REL-1.1 | pass | a stray cell |\n", encoding="utf-8")

    with pytest.raises(ValueError, match="REL-1.1"):
        page.checklist_verdicts(table)


def test_the_page_says_why_it_shows_fewer_cases_than_the_slots_hold() -> None:
    cases = [(_case("paytable", "REL-1.1", key=f"k{n}") | {"expected_exact": "x"}, kit.Result("not_run", "x")) for n in range(3)]
    cases.append((_case("sound", "REL-6.2"), kit.Result("not_run", "x")))
    item = {"slot": "slot_milk", "title": "Milk Runners", "build": "x", "shared": [], "note": "", "cases": cases,
            "checks": [], "checklist": {}}

    html = page.render([item])

    assert "кейсів 4, якщо рахувати кожну комбінацію виплат окремо" in html
    assert "в один кейс, тому тут їх 2." in html
    assert "якщо рахувати кожну комбінацію" not in page.render([item | {"cases": cases[3:]}])


def test_checks_are_named_in_ukrainian_and_counts_agree() -> None:
    cases = [(_case("sound", "REL-6.2", key=f"k{n}"), kit.Result("not_run", "x")) for n in range(62)]
    rows = [{"check": check.__name__, "status": "pass", "fact": "1 of 1"} for check in page.run_all.CHECKS]
    item = {"slot": "slot_milk", "title": "Milk", "build": "x", "shared": [], "note": "", "cases": cases, "checks": rows,
            "checklist": {}}

    html = page.render([item])

    assert "62 кейси не проходились" in html and "Ланцюжок балансу" in html
    assert not [check.__name__ for check in page.run_all.CHECKS if f">{check.__name__}<" in html]




def test_slot_columns_are_found_by_name(tmp_path) -> None:
    table = tmp_path / "release_checklist_uk.md"
    table.write_text("| ID | Перевірка | Як | Доказ | GLIFO | Santa's | Milk |\n"
                     "|---|---|---|---|---|---|---|\n"
                     "| REL-1.1 | a | b | c | fail | немає | pass |\n", encoding="utf-8")

    found = page.checklist_verdicts(table)

    assert [found[name]["REL-1.1"] for name in ("slot_milk", "slot_santas_jugs", "slot_glifo_lighthouse")] == [
        "pass", "немає", "fail"]


def test_every_extra_case_has_a_status_and_a_fact() -> None:
    rows = page.load_extra()

    assert rows and len({row["id"] for row in rows}) == len(rows)
    for row in rows:
        assert row["id"].startswith("X-") and row["status"] in ("pass", "fail", "not_run"), row["id"]
        assert row["fact"].strip() and row["title"].strip() and row["slots"].strip(), row["id"]


def test_the_extra_tab_lists_every_case() -> None:
    rows = [{"id": "X-01", "area": "reload", "slots": "Milk Runners", "title": "Перезавантаження <x>", "steps": "s",
             "expected": "e", "status": "not_run", "fact": "новий гравець", "not_checked": "раунд", "evidence": ""},
            {"id": "X-02", "area": "gamble", "slots": "Milk Runners", "title": "Два натискання", "steps": "s",
             "expected": "e", "status": "pass", "fact": "один вибір", "not_checked": "", "evidence": ""}]

    html = page.render([], rows)

    assert 'data-tab="extra">Поза чеклістом</button>' in html and '<section id="extra">' in html
    assert all(row["id"] in html and row["fact"] in html for row in rows)
    assert "Перезавантаження &lt;x&gt;" in html and "не проходилось" in html


def test_a_crashed_check_leaves_the_page_that_is_sent_as_it_was(tmp_path, monkeypatch) -> None:
    out, results = tmp_path / "page.html", tmp_path / "results.csv"
    out.write_text("yesterday", encoding="utf-8")
    monkeypatch.setattr(page, "RESULTS", results)
    monkeypatch.setattr(page.run_all, "run", lambda _slots, path: path.write_text("x,the check crashed: boom\n", encoding="utf-8"))

    assert page.main([str(out)]) == 1
    assert out.read_text(encoding="utf-8") == "yesterday"


def test_the_missing_files_fact_names_both_counts(tmp_path) -> None:
    import check_files_missing

    for run, ts, lines in (("2026-12-22_z", "2026-12-22T09:00:00", ["403 /a.avif", "403 /b.avif", "403 /c.avif"]),
                           ("2026-12-22_a", "2026-12-22T13:00:00", ["403 /a.avif"])):
        folder = tmp_path / "tools/testdata/deployment" / "report" / "evidence" / "slot_milk" / run
        folder.mkdir(parents=True)
        (folder / "frames.jsonl").write_text(json.dumps({"seq": 0, "ts": ts, "dir": "in", "payload": "0{}"}) + "\n", encoding="utf-8")
        (folder / "http_errors.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = check_files_missing.check(kit.Slot("slot_milk", tmp_path))

    assert result.status == "fail"
    assert result.fact == "1 file(s) refused in the newest recording, 3 across 2 recording(s)"


def test_the_case_page_names_the_recording_without_a_repository_path():
    assert page.evidence_name("tools/testdata/deployment/report/evidence/slot_milk") == "slot_milk"


def test_every_recorded_fact_is_shown_in_ukrainian():
    base = Path(__file__).resolve().parents[3]
    with (base / "tools/testdata/testing/test_cases/results.csv").open(encoding="utf-8-sig", newline="") as handle:
        facts = [row["fact"] for row in csv.DictReader(handle) if row["fact"]]
    english = re.compile(r"\b(the|of|no|not|is|are|in|with|rows?|wins?|bets?|boards?|text|texts|all|seen|from)\b")

    left = sorted({shown for shown in map(page.fact_uk, facts) if english.search(shown)})
    assert facts and left == [], left[:5]


def test_the_facts_of_the_newer_answers_are_shown_in_ukrainian():
    for fact in ("2 of 9 shown balances do not match the server: run: the screen shows 5",
                 "every recording of this slot is empty: the game was never opened",
                 "no translation of the rule was fetched", "no translation holds a text with numbers"):
        assert page.fact_uk(fact) != fact, fact


def test_a_checklist_mark_beside_a_case_nobody_ran_says_it_is_about_the_item_not_the_case() -> None:
    case = _case("balance", "REL-1.2", "k") | {"id": "TC-1", "priority": "High", "steps": "a", "expected_exact": "b"}

    row = page._case_row(case, SimpleNamespace(status="not_run", fact="f", evidence=""), {"REL-1.2": "pass"})

    assert "цей кейс не проходився; пункт чекліста закрито іншими перевірками: REL-1.2: pass" in row


def test_the_overpay_of_the_case_page_says_why_it_counts_more_than_the_report() -> None:
    fact = page.fact_uk("9 of 15 bonuses overpaid, 19 of 136 wins, 12.10 USD")

    assert fact.endswith("різниця 12.10 USD (усі записи разом із повторними купівлями, тому числа більші, ніж у звіті)")


def test_an_unknown_fact_is_shown_as_it_is():
    assert page.fact_uk("something new happened") == "something new happened"


def test_a_crash_inside_a_case_check_is_not_published_as_not_run(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(page, "render", lambda *args: "<td>the check crashed: KeyError: x</td>")
    for name in ("collect", "load", "load_extra"):  # the screen verdicts need pictures, which the package has not
        monkeypatch.setattr(page, name, lambda *args: [])
    with pytest.raises(RuntimeError):
        page.build(tmp_path / "p.html")
    assert not (tmp_path / "p.html").exists()


def _payout(symbol: str, count: int) -> dict:
    case = _case("paytable", f"initial_state settings.paytable.{symbol}.{count}; REL-1.1")
    return case | {"id": f"TC-X-{symbol}{count}", "steps": f"Зіграти спіни, доки на одній лінії випаде {count} × {symbol}; ставка 0.5 USD",
                   "expected_exact": f"{count} × {symbol}: виграш {count} USD"}


def test_a_case_that_waits_for_a_random_event_is_told_apart() -> None:
    assert page.by_event(_payout("H1", 3))
    assert page.by_event(_case("free_spins", "r") | {"steps": "Під час фріспінів отримати 3 скатери"})
    assert page.by_event(_case("hold_and_win", "REL-3.4") | {"steps": "Зібрати повне поле в Hold&Win (рідкісна подія)"})
    assert not page.by_event(_case("sound", "REL-6.2") | {"steps": "Вимкнути звук і перезавантажити сторінку"})


def test_the_payouts_of_a_slot_are_one_case_with_every_combination_inside() -> None:
    cases = [(_payout("H1", 3), kit.Result("pass", "1")), (_payout("H1", 4), kit.Result("fail", "2")),
             (_payout("L1", 3), kit.Result("not_run", "x")), (_case("sound", "REL-6.2"), kit.Result("pass", "y"))]
    folded = page.fold("slot_milk", cases)
    assert [c["id"] for c, _ in folded] == ["TC-MILK-PAYOUTS", "TC-X-1"]
    case, result = folded[0]
    assert result.status == "fail" and "перевірено 2 з 3" in result.fact and "не зійшлося 1" in result.fact
    assert [r.status for _, r in case["rows"]] == ["pass", "fail", "not_run"]
    passed = page.fold("slot_milk", [(_payout("H1", 3), kit.Result("pass", "1"))])
    assert passed[0][1].status == "pass"
    assert page.fold("slot_milk", [(_payout("H1", 3), kit.Result("not_run", "x"))])[0][1].status == "not_run"


def test_the_slot_shows_the_core_set_and_the_cases_that_need_a_cheat_apart() -> None:
    cases = [(_payout("H1", 3), kit.Result("not_run", "x")), (_payout("H1", 4), kit.Result("not_run", "x")),
             (_case("sound", "REL-6.2"), kit.Result("pass", "y"))]
    item = {"slot": "slot_milk", "title": "Milk", "build": "x", "shared": [], "note": "", "cases": cases, "checks": [], "checklist": {}}
    html = page.render([item])
    core, event = html.split("За подією", 1)
    assert "Основний набір" in core and "TC-X-1" in core and "TC-MILK-PAYOUTS" in event
    assert "чіти" in event and "3 × H1" in event and "4 × H1" in event
    assert "Кейсів: 2" in html and '"not_run": 1' in html and '"pass": 1' in html
    assert "Комбінацій виплат перевірено: 0 з 2" in html  # folding must not hide how many were judged


def test_a_case_is_shown_as_a_title_and_numbered_steps_each_with_what_is_seen() -> None:
    case = _case("balance", "REL-1.4") | {"title": "Гравець платить <раз>", "steps": "Записати баланс\nЗробити спін",
                                          "step_expected": "Баланс записаний\n\nБаланс менший на ставку\nРаунд один"}
    row = page._case_row(case, page.Result("not_run", "f"), {})

    assert "<b>Гравець платить &lt;раз&gt;</b>" in row
    assert "<li>Записати баланс<br><i>Очікувано:</i> Баланс записаний</li>" in row
    assert "<li>Зробити спін<br><i>Очікувано:</i> Баланс менший на ставку<br>Раунд один</li>" in row


def test_the_shared_preconditions_are_said_once_above_the_cases_of_a_slot(tmp_path) -> None:
    slot = _slot(tmp_path)
    [item] = page.collect([slot], [], [])
    item["cases"] = [(_case("balance", "REL-1.4") | {"precondition": "Демо слота відкрите\nБаланс видно", "title": "t"}, page.Result("not_run", "f")),
                     (_case("sound", "REL-6.2") | {"precondition": "Демо слота відкрите\nБаланс видно\nСтавка 1 USD", "title": "u"}, page.Result("not_run", "f"))]
    item["note"] = ""
    html = page._slot_panel(item, page.Counter(not_run=2))

    assert html.count("<li>Баланс видно</li>") == 1 and "<p>Передумови для всіх кейсів слота:</p>" in html
    assert "Передумови: Ставка 1 USD" in html
