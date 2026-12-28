"""Findings of the second review of the whole work: a sentence a reader could catch us on stays fixed."""
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parents[2]
REPORTS = "tools/testdata/deployment/report/reports"
CONTENT = f"{REPORTS}/report_content.json"
PIPELINE = f"{REPORTS}/QA_pipeline.html"
CV = "tools/testdata/deployment/cv/CV_Ihor_Kolodka_QA_v2.md"
CV_EN = "tools/testdata/deployment/cv/CV_Ihor_Kolodka_QA_en.md"

PORTFOLIO = "tools/testdata/deployment/report/portfolio/index.html"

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
    (CONTENT, "відповідей від розробника ще не було"),
    (CONTENT, "у Santa’s суму монет з бустами та множниками"),
    (PIPELINE, "github.com/IgorProgramist/slot-qa-toolkit"),
]
