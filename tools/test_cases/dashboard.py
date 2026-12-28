"""One page: bugs by slots. A failing cell that has a screen verdict shows its picture (F03 tool 4).

    py -3.14 -I tools/test_cases/dashboard.py        # writes reports/QA_DASHBOARD.html

Which slots a bug is on comes from the report content (held equal to bug_slots by a test); pictures and what was seen
come from screen_verdicts.csv.
"""

from __future__ import annotations

import base64
import html
import io
import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE, slots  # noqa: E402
from screen_verdicts import FILE as SCREEN_FILE, Verdict, load  # noqa: E402

REPORTS = Path("tools/testdata/deployment") / "report" / "reports"
ORDER = {"High": 0, "Medium": 1, "Low": 2}
CSS = """body{font-family:'Segoe UI',Arial,sans-serif;margin:16px;color:#161616}table{border-collapse:collapse;font-size:12px}
td,th{border:1px solid #ccc;padding:4px;vertical-align:top}th.slot{writing-mode:vertical-rl;text-align:left}
td.fail{background:#ffd9cc;text-align:center}td img{width:96px;display:block;cursor:zoom-in}td img:focus{width:640px}
td.name{min-width:240px;max-width:320px}"""


def _picture(path: Path, seen: str) -> str:
    if not path.is_file():
        return f"✕<br><small>{html.escape(seen)}</small>"
    image = Image.open(path).convert("RGB")
    image.thumbnail((640, 640))
    data = io.BytesIO()
    image.save(data, "JPEG", quality=70)
    return (f'<img tabindex="0" alt="{html.escape(seen)}" title="{html.escape(seen)}" '
            f'src="data:image/jpeg;base64,{base64.b64encode(data.getvalue()).decode()}">')


def build(bugs: list[dict], verdicts: list[Verdict], names: list[str], base: Path) -> str:
    seen = {(v.bug, v.slot): v for v in verdicts if v.status == "fail"}
    head = "".join(f'<th class="slot">{html.escape(name[5:])}</th>' for name in names)
    rows = []
    for bug in sorted(bugs, key=lambda b: (ORDER[b["severity"].split()[0]], b["id"])):
        cells = []
        for name in names:
            if name not in bug["slots"]:
                cells.append("<td></td>")
                continue
            verdict = seen.get((bug["id"], name))
            shown = _picture(Path(base) / verdict.picture, verdict.fact) if verdict else "✕"
            cells.append(f'<td class="fail">{shown}</td>')
        rows.append(f'<tr><td class="name"><b>{html.escape(bug["id"])}</b> · {html.escape(bug["severity"].split()[0])}<br>'
                    f'{html.escape(bug["title"])}</td>{"".join(cells)}</tr>')
    return ('<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><title>Баг × слот</title>'
            f"<style>{CSS}</style></head><body><h1>Баги по 12 слотах (демо, не stage)</h1>"
            "<p>Позначена клітинка: баг є на цьому слоті. Картинка відкривається кліком.</p>"
            f"<table><tr><th>Баг</th>{head}</tr>{''.join(rows)}</table></body></html>")


def main() -> int:
    if not (BASE / SCREEN_FILE).is_file():  # without it every cell would be a bare cross
        print(f"no {SCREEN_FILE.as_posix()}: the dashboard is not built", file=sys.stderr)
        return 1
    content = json.loads((BASE / REPORTS / "report_content.json").read_text(encoding="utf-8"))
    out = BASE / REPORTS / "QA_DASHBOARD.html"
    fresh = out.with_name(out.name + ".new")
    fresh.write_text(build(content["bugs"], load(BASE), [slot.name for slot in slots()], BASE), encoding="utf-8")
    fresh.replace(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
