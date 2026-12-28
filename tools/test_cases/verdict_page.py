"""The pictures of one screen check side by side, a verdict per slot by clicking, a CSV back (F03 tool 5).

    py -3.14 -I tools/test_cases/verdict_page.py page money money_format BUG-10   # pictures/<slot>_money.png
    py -3.14 -I tools/test_cases/verdict_page.py take <downloaded.csv>            # into screen_verdicts.csv

A row needs a status, what was seen and its picture; one bad row and nothing is written.
"""

from __future__ import annotations

import base64
import csv
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE, slots  # noqa: E402
from matrix_verdicts import PICTURES, write  # noqa: E402
from screen_verdicts import FILE, STATUSES, Verdict  # noqa: E402

FIELDS = list(Verdict.__dataclass_fields__)
SCRIPT = """document.getElementById('save').onclick=function(){
const quote=v=>'"'+v.replaceAll('"','""')+'"';
const rows=[%s];
for(const card of document.querySelectorAll('.card')){
const status=card.querySelector('select').value;if(!status)continue;
const d=card.dataset;rows.push([d.slot,d.check,'',d.bug,status,card.querySelector('input').value,d.picture].map(quote).join(','));}
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([rows.join('\\n')],{type:'text/csv'}));
a.download='verdicts.csv';a.click();};"""
CSS = """body{font-family:'Segoe UI',Arial,sans-serif;margin:16px}.cards{display:flex;flex-wrap:wrap;gap:12px}
.card{border:1px solid #ccc;padding:8px;width:640px}.card img{max-width:100%}.card input{width:420px}"""


def build(suffix: str, check: str, bug: str, names: list[str], base: Path) -> str:
    cards = []
    for slot in names:
        picture = PICTURES / f"{slot}_{suffix}.png"
        path = Path(base) / picture
        if not path.is_file():
            continue
        choices = "".join(f"<option>{status}</option>" for status in ("", *STATUSES))
        cards.append(
            f'<div class="card" data-slot="{slot}" data-check="{html.escape(check)}" data-bug="{html.escape(bug)}" '
            f'data-picture="{picture.as_posix()}"><b>{slot}</b><br>'
            f'<img alt="{slot}" src="data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}"><br>'
            f'<select>{choices}</select> <input placeholder="що видно"></div>')
    if not cards:
        raise FileNotFoundError(f"no picture *_{suffix}.png in {Path(base) / PICTURES}")
    header = ",".join(f"'{name}'" for name in FIELDS)
    return ('<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><title>Вердикти</title>'
            f"<style>{CSS}</style></head><body><h1>{html.escape(check)} · {html.escape(bug)}</h1>"
            f'<p><button id="save">Зберегти CSV</button></p><div class="cards">{"".join(cards)}</div>'
            f"<script>{SCRIPT % f'[{header}].join()'}</script></body></html>")


def take(answers: Path, base: Path) -> int:
    """Every row is checked first; the file of verdicts changes only when all are good."""
    with Path(answers).open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    known = {slot.name for slot in slots(Path(base))}
    for number, row in enumerate(rows, start=2):
        if row.get("slot") not in known or not (row.get("check") or "").strip() or not (row.get("bug") or "").strip():
            raise ValueError(f"row {number}: needs a listed slot, a check and a bug: {row}")
        picture = Path(base) / (row.get("picture") or "")
        if row.get("status") not in STATUSES or not (row.get("fact") or "").strip() or not picture.is_file():
            raise ValueError(f"row {number}: needs a status, what was seen and an existing picture: {row}")
    write(rows, Path(base) / FILE)
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 4 and args[0] == "page":
        out = BASE / "tools/testdata/testing" / "test_cases" / f"verdicts_{args[1]}.html"
        out.write_text(build(args[1], args[2], args[3], [s.name for s in slots()], BASE), encoding="utf-8")
        print(out)
        return 0
    if len(args) == 2 and args[0] == "take":
        print(take(Path(args[1]), BASE), "verdict(s) written")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
