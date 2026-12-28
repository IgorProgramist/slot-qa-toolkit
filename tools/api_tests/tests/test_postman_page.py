"""F08 T10: POSTMAN.html says what each collection checks, how to run it and what the last run showed."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api_tests import postman_page  # noqa: E402

NEWMAN = {"run": {"stats": {"requests": {"total": 12, "failed": 0}, "assertions": {"total": 36, "failed": 2}},
                  "failures": [{"source": {"name": "slot_milk client"}, "error": {"test": "Strict-Transport-Security is set"}},
                               {"source": {"name": "slot_glifo client"}, "error": {"test": "Strict-Transport-Security is set"}}],
                  "timings": {"started": 1798329600000}}}


def test_a_newman_report_is_kept_as_counts_and_what_failed() -> None:
    kept = postman_page.summary(NEWMAN)

    assert kept["requests"] == 12 and kept["assertions"] == 36 and kept["failed"] == 2
    assert kept["failures"] == {"Strict-Transport-Security is set": ["slot_milk client", "slot_glifo client"]}
    assert kept["day"] == "2026-12-27"


def test_the_page_has_six_blocks_with_a_command_each_and_says_what_was_not_run(tmp_path) -> None:
    (tmp_path / "security_headers.json").write_text(json.dumps(postman_page.summary(NEWMAN)), encoding="utf-8")

    html = postman_page.render(tmp_path)

    assert html.count("<h3>") == 6 and html.count("newman run atata_") == 6 and html.count("не перевірено") == 5
    assert "Strict-Transport-Security is set" in html and "36" in html and "2 не пройшли" in html
    assert '<a href="../START_HERE.html">' in html and "<script" not in html and "--delay-request 2000" in html


def test_keep_without_a_folder_says_how_to_call_it(capsys) -> None:
    assert postman_page.main(["--keep"]) == 2
    assert "--keep" in capsys.readouterr().err


def test_the_red_header_checks_are_explained_as_advice_not_a_game_bug() -> None:
    html = postman_page.render()

    assert "не помилка гри" in html and "cloudfront.net" in html and "OWASP" in html
