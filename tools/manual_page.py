"""MANUAL_TESTING.html (and its PDF): what was done on two slots by hand-style testing, with proof for every line.

    py -3.14 -I -X utf8 tools/manual_page.py [--no-pdf]

Words from manual_content_uk.json, bugs from report_content.json; a bug shows its first picture.
"""

import base64
import json
import sys
from html import escape
from io import BytesIO
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.shell import STYLE  # noqa: E402

BASE = Path(__file__).resolve().parents[1]
WORDS = BASE / "tools" / "manual_content_uk.json"
CONTENT = BASE / "testdata/deployment/report/reports/report_content.json"
OUT = BASE / "testdata/deployment/report/reports/MANUAL_TESTING.html"
SHORT = OUT.with_name("MANUAL_TESTING_short.html")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


def _table(head: list[str], rows: list[list[str]]) -> str:
    cells = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + f"</tr>{cells}</table>"


def _picture(path: Path, width: int = 900) -> str:
    """A JPEG no wider than the page: a full-size screen would make the page tens of megabytes."""
    with Image.open(path) as image:
        small = image.convert("RGB")
    small.thumbnail((width, width * 2))
    out = BytesIO()
    small.save(out, "JPEG", quality=70, optimize=True)
    return f'<img alt="{escape(path.stem)}" src="data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode("ascii")}">'


def _proof(proof: str, base: Path) -> str:
    """A bug id links to its block below; a picture is shown small; a recording is named."""
    if proof.startswith("BUG-"):
        return f'<a href="#{proof}">{proof}</a>'
    path = base / proof
    if path.suffix.lower() in MIME:
        return f'<span class="shot">{_picture(path, 440)}</span>'
    return f"запис <code>{escape('/'.join(path.parts[-3:]))}</code>"


def _bug(bug: dict, base: Path) -> str:
    pictures = [base / p for p in bug.get("images", []) if Path(p).suffix.lower() in MIME]  # a listed one that is gone raises
    shown = f'<figure class="shot">{_picture(pictures[0])}</figure>' if pictures else "<p>Знімка нема: це запити файлів, на екрані їх не видно.</p>"
    level = bug["severity"].split(" ")[0]
    return (f'<section class="bug" id="{bug["id"]}"><h3>{bug["id"]} [{level}] {escape(bug["title"])}</h3>'
            f"<p><b>Очікував:</b> {escape(bug.get('expected', ''))}</p><p><b>Отримав:</b> {escape(bug.get('actual', ''))}</p>{shown}</section>")


def build(words: dict, bugs: dict[str, dict], base: Path) -> str:
    slots = {slot["id"] for slot in words["slots"]}
    mine = [bug for bug in bugs.values() if slots & set(bug.get("slots") or [])]
    mine.sort(key=lambda bug: (("High", "Medium", "Low").index(bug["severity"].split(" ")[0]), bug["id"]))
    approaches = [[escape(name), escape(how), ", ".join(
        f'<a href="#{found}">{found}</a>' if found.startswith("BUG-") else escape(found) for found in result.split(", "))]
        for name, how, result in words["approaches"]]
    results = "".join(
        f"<h3>{escape(slot['title'])}</h3>"
        + _table(["Що перевірив", "Результат", "Доказ"], [[escape(r["what"]), escape(r["result"]), _proof(r["proof"], base)] for r in slot["results"]])
        for slot in words["slots"])
    body = (
        f"<h2>Що попросили</h2><p>{escape(words['asked'])}</p>"
        "<h2>Середовище</h2><ul>" + "".join(f"<li>{escape(line)}</li>" for line in words["environment"]) + "</ul>"
        "<h2>Підходи та що кожен знайшов</h2>" + _table(["Підхід", "Як", "Знайшов"], approaches)
        + "<h2>Кроки на кожному слоті</h2>" + _table(["Крок", "Час, орієнтовно"], [[escape(a), escape(b)] for a, b in words["steps"]])
        + f"<h2>Результати</h2>{results}"
        + "<h2>Баги цих двох слотів</h2>" + "".join(_bug(bug, base) for bug in mine)
        + "<h2>Що не встиг і чому, що зробив би за тиждень</h2><ul>" + "".join(f"<li>{escape(line)}</li>" for line in words["not_done"]) + "</ul>"
        + f"<h2>Висновок</h2><p>{escape(words['verdict'])}</p>"
    )
    style = STYLE + "\n.shot img{max-width:100%}td .shot img{width:220px}.bug{margin:24px 0}ul{padding-left:18px;list-style:disc}@media print{body{background:#fff;color:#000}}"
    return ('<!DOCTYPE html>\n<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(words['title'])}</title><style>{style}</style></head><body><main><header><div><h1>{escape(words['title'])}</h1></div></header>"
            f"{body}</main></body></html>\n")


def short(words: dict, bugs: dict[str, dict]) -> str:
    """The same testing in words only, for a reader who has five minutes; each bug leads to its block of the full page."""
    slots = {slot["id"] for slot in words["slots"]}
    mine = sorted((bug for bug in bugs.values() if slots & set(bug.get("slots") or [])),
                  key=lambda bug: (("High", "Medium", "Low").index(bug["severity"].split(" ")[0]), bug["id"]))
    found = "".join(f'<li><a href="{OUT.name}#{bug["id"]}">{bug["id"]}</a> [{bug["severity"].split(" ")[0]}] {escape(bug["title"])}</li>'
                    for bug in mine)
    checked = "".join(
        f"<h3>{escape(slot['title'])}</h3><ul>"
        + "".join(f"<li>{escape(r['what'])}: {escape(r['result'])}</li>" for r in slot["results"]) + "</ul>"
        for slot in words["slots"])
    body = (
        f"<p>{escape(words['asked'])}</p>"
        "<h2>Підходи</h2><ul>" + "".join(f"<li><b>{escape(name)}.</b> {escape(how)}</li>" for name, how, _ in words["approaches"]) + "</ul>"
        "<h2>Середовище</h2><ul>" + "".join(f"<li>{escape(line)}</li>" for line in words["environment"]) + "</ul>"
        f"<h2>Що перевірив</h2>{checked}"
        f"<h2>Баги цих двох слотів</h2><ul>{found}</ul>"
        "<h2>Що не встиг</h2><ul>" + "".join(f"<li>{escape(line)}</li>" for line in words["not_done"]) + "</ul>"
        f"<h2>Висновок</h2><p>{escape(words['verdict'])}</p>"
        f'<p><a href="{OUT.name}">Повний звіт зі знімками та кроками</a></p>'
    )
    title = words["title"] + ": коротко"
    return ('<!DOCTYPE html>\n<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(title)}</title><style>{STYLE}\nul{{padding-left:18px;list-style:disc}}</style></head><body><main>"
            f"<header><div><h1>{escape(title)}</h1></div></header>{body}</main></body></html>\n")


def main(argv: list[str]) -> int:
    words = json.loads(WORDS.read_text(encoding="utf-8"))
    bugs = {bug["id"]: bug for bug in json.loads(CONTENT.read_text(encoding="utf-8"))["bugs"]}
    OUT.write_text(build(words, bugs, BASE), encoding="utf-8")
    print(OUT)
    SHORT.write_text(short(words, bugs), encoding="utf-8")
    print(SHORT)
    if "--no-pdf" not in argv:
        from report_build.pdf import build_pdf

        print(build_pdf(OUT, OUT.with_suffix(".pdf")))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
