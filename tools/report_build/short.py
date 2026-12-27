"""The short report: one page a lead reads in a minute, then every bug in one table (SHORTREP, PAGE1).

    py -3.14 -I tools/report_build/short.py <content.json> <out.html> [<out.pdf>] [--base <worklog folder>]

The words come from the content file: `bugs` as in the full report and `short` {top: [{id, line}], picture, questions:
[starts of `questions`], cards: {id: url}, rounds: {id: text}, notes}. A missing bug, card or picture stops the build.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from common.evidence_scan import scan_file  # noqa: E402
from report_build.full import CSS, _image, _move_into_place, _short_severity  # noqa: E402
from report_build.minimal import _text  # noqa: E402
from report_build.pdf import build_pdf  # noqa: E402

ORDER = {"High": 0, "Medium": 1, "Low": 2}
SHORT_CSS = "img{max-height:300px;width:auto}td{font-size:11px}td:first-child{white-space:nowrap}h2{margin-top:16px}"


def build_short(content: dict, base: Path, out: Path) -> Path:
    base, out, short = Path(base), Path(out), content["short"]
    bugs = {bug["id"]: bug for bug in content["bugs"]}
    picture = base / short["picture"]
    if not picture.is_file():
        raise FileNotFoundError(picture)
    top = "".join(
        f"<li><b>{_text(item['id'])} · {_text(_short_severity(bugs[item['id']]['severity']))}.</b> {_text(item['line'])}</li>"
        for item in short["top"])
    # By the start of the question, not by its number: a new question above must not change what is shown.
    chosen = [next((q for q in content["questions"] if q.startswith(start)), None) for start in short["questions"]]
    if None in chosen:
        raise KeyError(short["questions"][chosen.index(None)])
    questions = "".join(f"<li>{_text(question)}</li>" for question in chosen)
    rows = "".join(
        f"<tr><td>{_text(bug['id'])}</td><td>{_text(_short_severity(bug['severity']))}</td><td>{_text(bug['title'])}</td>"
        f"<td>{_text(short['rounds'].get(bug['id'], ''))}</td>"
        f"<td><a href=\"{_text(short['cards'][bug['id']])}\">картка</a></td></tr>"
        for bug in sorted(content["bugs"], key=lambda bug: (ORDER[bug["severity"].split()[0]], bug["id"])))
    notes = "".join(f"<p>{_text(line)}</p>" for line in short.get("notes", []))
    caption = f"<p><i>{_text(short['caption'])}</i></p>" if short.get("caption") else ""
    html = (
        f'<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><title>{_text(content["title"])}</title>'
        f"<style>{CSS}{SHORT_CSS}</style></head><body><h1>{_text(content['title'])}</h1>"
        f"<p>{_text(content.get('subtitle', ''))}</p>"
        f"<h2>За хвилину</h2><ul>{top}</ul>{_image(picture)}{caption}<h2>Три питання до команди</h2><ol>{questions}</ol>"
        f'<h2 id="all">Усі баги</h2><table><tr><th>Баг</th><th>Серйозність</th><th>Що не так</th><th>Раунд</th>'
        f"<th>Trello</th></tr>{rows}</table>{notes}</body></html>"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("content", type=Path)
    parser.add_argument("html", type=Path)
    parser.add_argument("pdf", type=Path, nargs="?")
    parser.add_argument("--base", type=Path, default=TOOLS.parent)
    args = parser.parse_args(argv)
    try:
        content = json.loads(args.content.read_text(encoding="utf-8"))
        args.html.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.html.parent) as scratch:
            built = [(build_short(content, args.base, Path(scratch) / args.html.name), args.html)]
            if args.pdf:
                built.append((build_pdf(built[0][0], Path(scratch) / args.pdf.name), args.pdf))
            hits = [hit for path, _ in built for hit in scan_file(path)]
            if hits:
                print(f"DO NOT SEND: {len(hits)} secret hit(s): {hits[0]}", file=sys.stderr)
                return 3
            _move_into_place(built)
    except Exception as error:  # a named failure, not a traceback (as full.py does)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
