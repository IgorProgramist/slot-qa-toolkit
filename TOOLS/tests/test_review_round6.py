"""Findings of the second review of the whole work: a sentence a reader could catch us on stays fixed."""
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parents[2]
REPORTS = "06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports"
CONTENT = f"{REPORTS}/report_content.json"
PIPELINE = f"{REPORTS}/QA_pipeline.html"
CV = "06_DEPLOYMENT/cv/CV_Ihor_Kolodka_QA_v2.md"
CV_EN = "06_DEPLOYMENT/cv/CV_Ihor_Kolodka_QA_en.md"

PORTFOLIO = "06_DEPLOYMENT/TECHNICAL_ASSIMENT/portfolio/index.html"

GONE = [
    (PORTFOLIO, "5 з 9 записаних бонусів"),
    (PORTFOLIO, "WebbyLab"),
    (CV, "та 257 тест-кейсів, створив"),  # WebbyLab: its package holds 5 test cases, 257 is the ATATA generator
    (CV_EN, "Filed 14 bugs"),
    (CONTENT, "14 багів з кроками"),
    (CONTENT, "щонайменше в 12 рядках"),  # 11 strings have the feminine agreement; the 12th was "a el", another slip
    (CONTENT, '["Autoplay, Turbo, Gamble, історія, реплей"'),  # the row stood twice
    (PIPELINE, "на GitHub ще не запускалась"),
    (PIPELINE, "Читання тексту зі скріншотів (потрібна нова бібліотека)"),  # common/ocr.py does it
]
SAID = [
    (PORTFOLIO, "6 з 11 записаних бонусів, 12 виграшів із 90, 8.15 USD"),
    (CV, "та 5 тест-кейсів"),
    (CONTENT, "щонайменше в 11 рядках"),
    (CONTENT, "27 розмірів телефонів"),
    (CONTENT, "Блокування екрана та дзвінок на телефоні"),  # not tried, so it is said
    (CONTENT, "виправлень від розробника ще не було"),
    (CONTENT, "Santa’s (крім Hold&Win)"),
    (PIPELINE, "прогін у приватному репозиторії GitHub зелений"),
]


def test_the_plan_of_the_pipeline_page_is_not_an_empty_list() -> None:
    page = (BASE / PIPELINE).read_text(encoding="utf-8-sig")
    plan = page.split("<h2>Що зроблю далі</h2>", 1)[1].split("</ul>", 1)[0]
    assert plan.count("<li>") >= 3


@pytest.mark.parametrize(("name", "text"), GONE)
def test_a_wrong_sentence_is_gone(name: str, text: str) -> None:
    assert text not in (BASE / name).read_text(encoding="utf-8-sig")


@pytest.mark.parametrize(("name", "text"), SAID)
def test_the_right_fact_is_said(name: str, text: str) -> None:
    assert text in (BASE / name).read_text(encoding="utf-8-sig")
