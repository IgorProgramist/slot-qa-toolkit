"""T20: one self-contained Ukrainian report built from recorded captures, and its PDF."""

import io
import json
import shutil
import re
import os
import subprocess
from pathlib import Path

import pytest

from common.config import FIXTURE_PATH
from report_build.full import build_full_report, main
from report_build.pdf import build_pdf, pdf_pages, pdf_text

HEX64 = "0123456789abcdef" * 4
def _png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (1, 1)).save(buffer, "PNG")  # a real picture: the report re-encodes it
    return buffer.getvalue()


PNG = _png()


def _content(tmp_path: Path, **changes) -> dict:
    (tmp_path / "shot.png").write_bytes(PNG)
    content = {
        "title": "Звіт тестування слотів",
        "intro": ["Перевірено демо з ігровими грошима."],
        "slots": [{"slug": "slot_milk", "captures": [str(FIXTURE_PATH)], "notes": ["Ручний прохід ще попереду."]}],
        "bugs": [{"id": "BUG-02", "title": "Переплата в бонусі", "severity": "High", "status": "відтворено", "steps": ["Купити бонус"],
                  "expected": "0.15 USD", "actual": "0.20 USD", "images": ["shot.png"]}],
        "tools": [{"name": "run_live", "command": "py -3.14 -I TOOLS/run_live.py slot_milk", "what": "прогін і звіт"}],
        "limits": ["Множник із сервера не підтверджує сам себе."],
        "not_tested": ["Інші браузери."],
    }
    content.update(changes)
    return content


def _build(tmp_path: Path, content: dict) -> str:
    return build_full_report(content, tmp_path, tmp_path / "out" / "report.html").read_text(encoding="utf-8")


def test_the_report_holds_the_slot_numbers_from_the_capture(tmp_path):
    html = _build(tmp_path, _content(tmp_path))

    for text in ("Звіт тестування слотів", "Milk Runners", "User344094", "збігається", "BUG-02", "0.15 USD", "run_live", "Інші браузери"):
        assert text in html, text


def test_the_report_is_one_file_without_outside_resources(tmp_path):
    html = _build(tmp_path, _content(tmp_path))

    assert "data:image/jpeg;base64," in html
    assert 'src="http' not in html and 'href="http' not in html.replace('href="https://trello.com', "")


def test_text_is_escaped_and_secrets_are_redacted(tmp_path):
    html = _build(tmp_path, _content(tmp_path, intro=[f"<script>x</script> session={HEX64}"]))

    assert "<script>x" not in html and HEX64 not in html


def test_a_missing_screenshot_or_capture_is_an_error_not_a_hole(tmp_path):
    content = _content(tmp_path)
    content["bugs"][0]["images"] = ["absent.png"]
    with pytest.raises(FileNotFoundError):
        _build(tmp_path, content)


def test_the_cli_builds_html_and_a_ukrainian_pdf(tmp_path):
    content = tmp_path / "content.json"
    content.write_text(json.dumps(_content(tmp_path), ensure_ascii=False), encoding="utf-8")

    assert main([str(content), str(tmp_path / "r.html"), str(tmp_path / "r.pdf"), "--base", str(tmp_path)]) == 0

    assert pdf_pages(tmp_path / "r.pdf") >= 1
    text = pdf_text(tmp_path / "r.pdf")
    assert "Звіт тестування слотів" in text and "Переплата" in text


def test_a_pdf_that_cannot_be_made_is_a_named_error(tmp_path):
    with pytest.raises(RuntimeError, match="pdf"):
        build_pdf(tmp_path / "absent.html", tmp_path / "x.pdf")


def test_the_built_report_is_checked_for_secrets_before_it_is_sent(tmp_path, monkeypatch):
    """Reviewer F4: redaction covers known shapes; the built file itself is checked too."""
    import report_build.full as full

    content = tmp_path / "content.json"
    content.write_text(json.dumps(_content(tmp_path), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(full, "scan_file", lambda path: ["r.html:1 session-value"])

    assert main([str(content), str(tmp_path / "r.html"), "--base", str(tmp_path)]) == 3


BASE = Path(__file__).resolve().parents[3]
GLIFO = "05_TESTING/real_samples/frames_glifo_freespins_2026-12-22.jsonl"


def _glifo(tmp_path: Path, captures: list[str], **bug) -> str:
    content = {"title": "t", "slots": [{"slug": "slot_glifo_lighthouse", "captures": captures, "verdict": "Не готово до релізу."}]}
    if bug:
        content["bugs"] = [{"id": "B", "title": "b", "severity": "High", "steps": ["s"], "expected": "e", "slot": "slot_glifo_lighthouse",
                            "status": "{bonus_bad} з {bonuses}; {wins_bad} з {wins}; {overpaid} USD", "actual": "a", **bug}]
    return build_full_report(content, BASE, tmp_path / "r.html").read_text(encoding="utf-8")


def test_captures_given_as_a_pattern_take_every_run_and_skip_runs_without_spins(tmp_path):
    """Reviewer E0: a run without the bug must not fall out of the numbers."""
    every = "06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence/slot_glifo_lighthouse/*/frames.jsonl"
    listed = sorted(BASE.glob(every))
    with_spins = [p for p in listed if '["spin",' in p.read_text(encoding="utf-8").replace('\\"', '"')]

    html = _glifo(tmp_path, [every])

    assert len(with_spins) < len(listed)  # the inventory capture has no spin
    assert f"<td>Записів гри (captures)</td><td>{len(with_spins)}</td>" in html


def test_bonus_numbers_are_counted_and_fill_the_bug_text(tmp_path):
    """Reviewers E-ide1, E-ide3: no hand-typed frequency."""
    html = _glifo(tmp_path, [GLIFO], boards=[])

    assert "1 з 1; 3 з 14; 3.05 USD" in html
    assert "Бонусів записано: 1, з вищою виплатою: 1" in html


def test_a_bug_can_show_the_board_of_a_wrong_win_from_the_captured_data(tmp_path):
    """Reviewer E2: the evidence of a payout bug is the board, not the shop screen."""
    html = _glifo(tmp_path, [GLIFO], boards=[{"capture": GLIFO, "seq": 99, "step": 29}])

    assert "відтворено з даних гри" in html and 'class="hit"' in html
    assert "W×2" in html and "за правилами 0.90" in html and "заплачено 1.2" in html


def test_a_board_that_is_not_in_the_capture_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="step 999"):
        _glifo(tmp_path, [GLIFO], boards=[{"capture": GLIFO, "seq": 99, "step": 999}])


def test_the_verdict_of_a_slot_and_the_vacancy_coverage_are_shown(tmp_path):
    """Reviewer E10."""
    content = _content(tmp_path, coverage=[["Reconnect", "ще ні", "не протестовано"]])
    content["slots"][0]["verdict"] = "Не готово до релізу."

    html = _build(tmp_path, content)

    assert "Не готово до релізу." in html and "Що з вакансії покрито" in html and "Reconnect" in html


def test_the_header_of_a_slot_comes_from_the_newest_capture(tmp_path):
    """The oldest Milk runs still hide the guest name as R."""
    content = {"title": "t", "slots": [{"slug": "slot_milk", "captures": ["06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence/slot_milk/*/frames.jsonl"]}]}

    html = build_full_report(content, BASE, tmp_path / "r.html").read_text(encoding="utf-8")

    assert "<td>Гостьовий користувач</td><td>R</td>" not in html and "<td>Гостьовий користувач</td><td>User" in html


def test_a_mismatch_names_the_capture_it_came_from(tmp_path):
    html = _glifo(tmp_path, ["06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence/slot_glifo_lighthouse/*/frames.jsonl"])

    assert "<td>2026-12-22_buy7</td><td>WIN " in html


def test_a_failed_print_says_what_failed(tmp_path, monkeypatch):
    stderr = "node:x\n  throw err;\nError: EBUSY: resource busy or locked, open 'r.pdf'\n    at open\n\nNode.js v24.0.0\n"
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 1, "", stderr))

    with pytest.raises(RuntimeError, match="EBUSY"):
        build_pdf(tmp_path / "r.html", tmp_path / "r.pdf")


def test_the_rules_check_of_two_readers_is_counted_into_the_slot(tmp_path):
    """AIX1: the numbers of the AI check come from code, never from the content file."""
    said = {"field": "free_spins.3", "value": 8, "quote": "3 Storm give 8 free spins"}
    invented = {"field": "max_multiplier", "value": 99999, "quote": "the cap is 99999 times the bet"}
    for name in ("A", "B"):
        (tmp_path / f"{name}.json").write_text(json.dumps({"facts": [said, invented]}), encoding="utf-8")
    rules = {"lang": "05_TESTING/real_samples/lang_en_glifo_lighthouse.json", "A": str(tmp_path / "A.json"), "B": str(tmp_path / "B.json")}
    content = {"title": "t", "slots": [{"slug": "slot_glifo_lighthouse", "captures": [GLIFO], "rules": rules}]}

    html = build_full_report(content, BASE, tmp_path / "r.html").read_text(encoding="utf-8")

    assert "Фактів, які обидва прочитання назвали однаково: 1" in html
    assert "з конфігом збігається: 1" in html and "розбіжність: 0" in html
    assert "Відповідей, які код відкинув (нема такої цитати або число не про це поле): 2" in html


def _dashboard(tmp_path: Path) -> dict:
    (tmp_path / "cases.csv").write_text(
        "id,feature,priority,steps,expected_exact\nTC-X-001,balance,High,Натиснути Spin,Баланс менший на ставку\n", encoding="utf-8"
    )
    content = _content(tmp_path)
    content["slots"][0] |= {"cases": "cases.csv", "verdict": "Вердикт повний.", "badge": ["critical", "Не готово до релізу"]}
    return content


def test_the_first_screen_shows_each_slot_as_a_tile_that_links_to_it(tmp_path):
    """DASH1: the state is a sign and a word, never colour alone."""
    html = _build(tmp_path, _dashboard(tmp_path))
    first = html.split("<h2", 1)[0]

    assert '<a class="tile critical" href="#slot_milk">' in first and "✖ Не готово до релізу" in first
    assert '<a href="#BUG-02">' in first
    assert '<h3 id="slot_milk">' in html and '<div class="bug" id="BUG-02">' in html


def test_every_test_case_is_in_the_html_with_a_filter(tmp_path):
    html = _build(tmp_path, _dashboard(tmp_path))

    assert "TC-X-001" in html and "Баланс менший на ставку" in html
    assert 'class="filter"' in html and "<script>" in html


def test_the_pdf_leaves_the_case_tables_to_the_html(tmp_path):
    out = tmp_path / "r.html"
    build_full_report(_dashboard(tmp_path), tmp_path, out)

    text = pdf_text(build_pdf(out, tmp_path / "r.pdf"))

    assert "TC-X-001" not in text and "Тест-кейсів: 1" in text


def test_the_short_answer_comes_before_everything_else(tmp_path):
    """A reader with two minutes: the first screen says what was found and what is needed."""
    html = _build(tmp_path, _dashboard(tmp_path) | {"summary": ["Перевірено три слоти.", "Головна знахідка: переплата."]})

    assert html.index("Головна знахідка: переплата.") < html.index('<div class="tiles">')
    assert "<h2>Коротко</h2>" in html


def test_a_bug_says_where_it_was_seen(tmp_path):
    content = _content(tmp_path)
    content["bugs"][0]["environment"] = "Chromium 141, Windows 11, 1920×1080, 2026-12-22"

    assert "<b>Середовище:</b> Chromium 141, Windows 11, 1920×1080, 2026-12-22" in _build(tmp_path, content)


def test_the_release_checklist_is_printed_from_its_markdown_table(tmp_path):
    (tmp_path / "checklist.md").write_text(
        "# Чеклист\n\nВступ.\n\n| ID | Перевірка | Як |\n|---|---|---|\n| REL-1.1 | Платить за `winInfo` | **авто** |\n",
        encoding="utf-8")

    html = _build(tmp_path, _content(tmp_path, checklist="checklist.md"))

    assert "<h2>Базовий релізний чекліст</h2>" in html
    assert "<td>REL-1.1</td><td>Платить за winInfo</td><td>авто</td>" in html


def test_the_named_cases_are_in_the_pdf(tmp_path):
    content = _dashboard(tmp_path)
    content["slots"][0]["sample_cases"] = ["TC-X-001"]
    out = tmp_path / "r.html"
    build_full_report(content, tmp_path, out)

    text = pdf_text(build_pdf(out, tmp_path / "r.pdf"))

    assert "Приклади тест-кейсів" in text and "TC-X-001" in text


def test_a_named_case_that_does_not_exist_is_an_error(tmp_path):
    content = _dashboard(tmp_path)
    content["slots"][0]["sample_cases"] = ["TC-NO-999"]

    with pytest.raises(ValueError, match="TC-NO-999"):
        _build(tmp_path, content)


def test_free_sections_keep_their_order_and_come_before_the_tools(tmp_path):
    """The first week and the AI plan: words only, under their own headings."""
    content = _content(tmp_path, sections=[{"title": "Перший тиждень", "intro": "Коротко про план.", "items": ["День 1: чекліст."]},
                                           {"title": "Що далі", "items": ["Figma проти гри."]}])

    html = _build(tmp_path, content)

    assert html.index("<h2>Перший тиждень</h2><p>Коротко про план.</p>") < html.index("<h2>Що далі</h2>") < html.index("Інструменти та автоматизація")
    assert "<li>День 1: чекліст.</li>" in html


def test_the_planted_errors_are_counted_from_the_named_recordings(tmp_path):
    """Every planted error has its row with both counts; a blind spot shows as 0 caught."""
    content = _content(tmp_path, tamper={"captures": [str(FIXTURE_PATH)], "names": {
        "win in the answer +0.10": "Виплата у відповіді +0.10",
        "a win missing from the steps and from the payout": "Виграш зник усюди"}})

    html = _build(tmp_path, content)

    assert "<h2>Чи ловить перевірка навмисну помилку</h2>" in html
    assert "<td>Виплата у відповіді +0.10</td><td>1</td><td>1</td>" in html
    assert "<td>Виграш зник усюди</td><td>1</td><td>1</td>" in html


def test_a_run_that_recorded_nothing_is_skipped(tmp_path):
    """A failed or still running capture leaves an empty frames file."""
    run = tmp_path / "runs" / "a_failed"
    run.mkdir(parents=True)
    (run / "frames.jsonl").write_text("", encoding="utf-8")
    good = tmp_path / "runs" / "b_good"
    good.mkdir()
    (good / "frames.jsonl").write_bytes((BASE / GLIFO).read_bytes())
    content = {"title": "t", "slots": [{"slug": "slot_glifo_lighthouse", "captures": ["runs/*/frames.jsonl"]}]}

    html = build_full_report(content, tmp_path, tmp_path / "r.html").read_text(encoding="utf-8")

    assert "<td>Записів гри (captures)</td><td>1</td>" in html


def test_a_report_with_a_secret_never_lands_where_it_could_be_sent(tmp_path, monkeypatch):
    """Reviewer G4: the old file must not be replaced by one that failed the check."""
    import report_build.full as full

    content = tmp_path / "content.json"
    content.write_text(json.dumps(_content(tmp_path), ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "r.html"
    out.write_text("the last clean report", encoding="utf-8")
    monkeypatch.setattr(full, "scan_file", lambda path: ["r.html:1 session-value"])

    assert main([str(content), str(out), str(tmp_path / "r.pdf"), "--base", str(tmp_path)]) == 3
    assert out.read_text(encoding="utf-8") == "the last clean report" and not (tmp_path / "r.pdf").exists()


def test_a_broken_content_file_is_a_named_failure_not_a_traceback(tmp_path, capsys):
    content = tmp_path / "content.json"
    content.write_text(json.dumps({"title": "t", "slots": "slot_milk"}), encoding="utf-8")

    assert main([str(content), str(tmp_path / "r.html"), "--base", str(tmp_path)]) == 1
    assert "TypeError" in capsys.readouterr().err


def test_a_pdf_that_cannot_be_replaced_leaves_the_old_pair_alone(tmp_path, monkeypatch):
    """A viewer that holds the PDF open: no new HTML beside an old PDF, and nothing left behind."""
    import report_build.full as full

    content = tmp_path / "content.json"
    content.write_text(json.dumps(_content(tmp_path), ensure_ascii=False), encoding="utf-8")
    out, pdf = tmp_path / "out" / "r.html", tmp_path / "out" / "r.pdf"
    out.parent.mkdir()
    out.write_text("old html", encoding="utf-8")
    pdf.write_bytes(b"old pdf")
    replace = os.replace

    def locked(source, target):
        if str(target).endswith(".pdf"):
            raise PermissionError("the file is open in a viewer")
        replace(source, target)

    monkeypatch.setattr(full.os, "replace", locked)

    assert main([str(content), str(out), str(pdf), "--base", str(tmp_path)]) == 1
    assert out.read_text(encoding="utf-8") == "old html" and pdf.read_bytes() == b"old pdf"
    assert sorted(p.name for p in out.parent.iterdir()) == ["r.html", "r.pdf"]


def test_a_pdf_in_another_folder_is_never_moved_across_it(tmp_path, monkeypatch):
    """Another drive refuses a move: each file is staged beside its own target."""
    import report_build.full as full

    content = tmp_path / "content.json"
    content.write_text(json.dumps(_content(tmp_path), ensure_ascii=False), encoding="utf-8")
    out, pdf = tmp_path / "out" / "r.html", tmp_path / "other" / "r.pdf"
    replace = os.replace

    def same_folder_only(source, target):
        if Path(source).parent != Path(target).parent:
            raise OSError(17, "cannot move to a different drive")
        replace(source, target)

    monkeypatch.setattr(full.os, "replace", same_folder_only)

    assert main([str(content), str(out), str(pdf), "--base", str(tmp_path)]) == 0
    assert out.exists() and pdf.exists()


def test_a_fact_of_the_config_is_counted_once_per_slot_however_many_runs_were_recorded(tmp_path):
    """"The game states this number twice" is one check: eight recordings must not show it as eight passes."""
    from run_slice import analyse

    findings, *_ = analyse(FIXTURE_PATH)
    matched = [f for f in findings if f.verdict.value == "match"]
    once = sum(f.id.startswith("SRC ") for f in matched)
    content = _content(tmp_path, slots=[{"slug": "slot_milk", "captures": [str(FIXTURE_PATH), str(FIXTURE_PATH)]}])

    assert once and f"збігається: {2 * len(matched) - once} " in _build(tmp_path, content)


def test_the_table_of_all_slots_is_counted_from_the_recordings_and_names_the_unrecorded(tmp_path):
    """ALL12: every slot of the public list has a row; numbers come from its captures, never typed."""
    (tmp_path / "slots.json").write_text(json.dumps({"slots": [{"slug": "slot_milk"}, {"slug": "slot_none"}]}), encoding="utf-8")
    folder = tmp_path / "evidence" / "slot_milk" / "run1"
    folder.mkdir(parents=True)
    shutil.copy(FIXTURE_PATH, folder / "frames.jsonl")
    overview = {"slots": "slots.json", "captures": "evidence/{slot}/*/frames.jsonl"}

    html = _build(tmp_path, _content(tmp_path, overview=overview))

    table = html.split("Усі слоти", 1)[1]
    assert "slot_none" in table and "не записувався" in table
    assert re.search(r"<td>slot_milk</td><td>[^<]*</td><td>1</td><td>1</td><td>\d+</td><td>0</td>", table)


def test_the_steps_of_a_listed_case_stay_apart_in_one_table_cell() -> None:
    import report_build.full as full

    shown = full._cases([{"id": "TC-1", "feature": "balance", "priority": "High", "steps": "Записати баланс\nЗробити спін", "expected_exact": "Раунд\nОдин"}])

    assert "Записати баланс; Зробити спін" in shown and "Раунд; Один" in shown
