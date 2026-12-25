"""One page of a UI run (window_matrix.mjs --game, screens.mjs): slot by screen size, each finding drawn in red.

    py -3.14 -I -X utf8 TOOLS/qa_tools/ui_gallery.py --runs <folder of run folders> --out <dir> [--baseline <file.json>]

Run folders are named as ui_plan.py names them: <slot>_phone, <slot>_desktop, screens_<slot>_<lang>. Overlaps listed in
the baseline (ui_baseline.json: by design) are left out. Writes gallery.html, marked/*.png, findings.csv and drafts.json
(one bug draft per slot and defect, to be checked by hand). Exit 0 nothing new, 1 new findings or a run without its
hits.csv, 2 no run folder.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageDraw

BASELINE = Path(__file__).with_name("ui_baseline.json")
FOLDER = re.compile(r"(?:(?P<slot>.+)_(?P<on>phone|desktop)|screens_(?P<screens>.+)_(?P<lang>[a-z]{2}))$")


@dataclass(frozen=True)
class Finding:
    slot: str
    folder: str
    where: str  # the size of a matrix run, "<lang> <screen>" of a screen walk
    picture: str  # file name inside the run folder
    kind: str  # "tap taken", "cut off", "off screen", "not filled in"
    button: str
    taken_by: str
    share: str
    box: tuple[int, int, int, int] | None


@dataclass(frozen=True)
class Known:
    button: str
    taken_by: str
    max_share: int = 100


def _rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _box(row: dict[str, str]) -> tuple[int, int, int, int] | None:
    try:
        return int(row["x"]), int(row["y"]), int(row["w"]), int(row["h"])
    except (KeyError, TypeError, ValueError):  # a run made before the boxes were written
        return None


def read_run(folder: Path) -> tuple[str, list[str], list[Finding]]:
    """(slot, the places it measured, its findings) of one run folder."""
    parts = FOLDER.fullmatch(folder.name)
    slot, lang = (parts["slot"] or parts["screens"]), parts["lang"]
    prefix = "game_" if not lang else ""
    measured = sorted(p.stem.removeprefix("game_") for p in folder.glob(f"{prefix}*.png")) if not lang else []
    found: list[Finding] = []

    def add(row: dict[str, str], kind: str, button: str, taken_by: str) -> None:
        place = row.get("size") or row["screen"]
        picture = f"{prefix}{re.sub(r'[^\w.-]+', '_', place)}.png"
        found.append(Finding(slot, folder.name, f"{lang} {place}" if lang else place, picture, kind, button, taken_by,
                             row.get("share", ""), _box(row)))

    for row in _rows(folder / "hits.csv"):
        add(row, "tap taken", row["button"], row["taken_by"])
    for row in _rows(folder / "text_issues.csv"):
        add(row, row["kind"], row["text"], "")
    return slot, measured, found


def known_overlaps(path: Path) -> list[Known]:
    return [Known(e["button"], e["taken_by"], e.get("max_share", 100)) for e in json.loads(path.read_text(encoding="utf-8"))]


def is_known(finding: Finding, known: list[Known]) -> bool:
    return finding.kind == "tap taken" and any(
        finding.button == k.button and finding.taken_by == k.taken_by and int(finding.share or 0) <= k.max_share for k in known)


def mark(runs: Path, out: Path, finding: Finding, done: dict[str, Path]) -> str:
    """The picture of the finding with its box in red, one copy per picture holding all its boxes; "" without one."""
    source = runs / finding.folder / finding.picture
    if not source.is_file():
        return ""
    name = f"{finding.folder}_{finding.picture.removeprefix('game_')}"
    target = done.get(name)
    image = Image.open(target or source).convert("RGB")
    if finding.box:
        x, y, width, height = finding.box
        ImageDraw.Draw(image).rectangle([x, y, x + width - 1, y + height - 1], outline=(255, 0, 0), width=3)
    target = done[name] = out / "marked" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, optimize=True)
    return f"marked/{name}"


def _describe(finding: Finding) -> str:
    if finding.kind == "tap taken":
        return f'"{finding.button}": {finding.share}% of its taps go to "{finding.taken_by}"'
    return f'{finding.kind}: "{finding.button}"'


def drafts(found: list[Finding], pictures: dict[Finding, str]) -> list[dict]:
    """One draft per slot and defect, with every place it showed; the id and the words are finished by hand."""
    groups: dict[tuple[str, str, str, str], list[Finding]] = {}
    for finding in found:
        groups.setdefault((finding.slot, finding.kind, finding.button, finding.taken_by), []).append(finding)
    result = []
    for (slot, _, _, _), same in groups.items():
        places = ", ".join(dict.fromkeys(f.where for f in same))
        first = same[0]
        result.append({
            "id": "BUG-??", "line": f"<b>BUG-?? (Low), {html.escape(slot)}:</b> {html.escape(_describe(first))}.",
            "slots": [slot], "slot": slot, "title": f"{slot}: {_describe(first)}", "severity": "Low (draft)",
            "status": "draft: check by hand before it is filed", "environment": places,
            "steps": [f"Open {slot} and set the window to {first.where}.", "Answer the start windows and press Play."],
            "expected": "Every button and text is whole and every tap on a button goes to it.", "actual": _describe(first),
            "images": [pictures[first]] if pictures[first] else [], "seen": f"Measured at: {places}.", "round_ids": [],
        })
    return result


def _page(slots: dict[str, set[str]], found: list[Finding], pictures: dict[Finding, str]) -> str:
    sizes = sorted({size for measured in slots.values() for size in measured})
    head = "".join(f"<th>{html.escape(size)}</th>" for size in sizes)
    rows = []
    for slot in sorted(slots):
        cells = []
        for size in sizes:
            here = [f for f in found if f.slot == slot and f.where == size]
            if here:
                cells.append(f'<td class="bad"><a href="#{html.escape(slot)}">{len(here)}</a></td>')
            else:
                cells.append('<td class="ok">ok</td>' if size in slots[slot] else '<td class="none">-</td>')
        rows.append(f"<tr><th>{html.escape(slot)}</th>{''.join(cells)}</tr>")
    sections = []
    for slot in sorted({f.slot for f in found}):
        items = []
        for f in (f for f in found if f.slot == slot):
            picture = f'<a href="{html.escape(pictures[f])}"><img src="{html.escape(pictures[f])}" loading="lazy"></a>' if pictures[f] else ""
            items.append(f"<figure>{picture}<figcaption>{html.escape(f.where)}: {html.escape(_describe(f))}</figcaption></figure>")
        sections.append(f'<h2 id="{html.escape(slot)}">{html.escape(slot)}</h2><div class="grid">{"".join(items)}</div>')
    return ('<!doctype html><meta charset="utf-8"><title>UI: slot by screen size</title><style>'
            "body{font:14px system-ui;margin:16px}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:3px 6px}"
            "thead th{writing-mode:vertical-rl}.ok{background:#e7f6e7}.bad{background:#ffd9d9;font-weight:700}.none{color:#999}"
            ".grid{display:flex;flex-wrap:wrap;gap:12px}figure{margin:0;width:260px}img{max-width:260px;max-height:420px}"
            f"</style><h1>UI: slot by screen size</h1><table><thead><tr><td></td>{head}</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>{''.join(sections)}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="ui_gallery.py")
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    args = parser.parse_args(argv)
    folders = sorted(p for p in args.runs.glob("*") if p.is_dir() and FOLDER.fullmatch(p.name))
    if not folders:
        print(f"no run folder in {args.runs}", file=sys.stderr)
        return 2
    known = known_overlaps(args.baseline)
    slots: dict[str, set[str]] = {}
    found: list[Finding] = []
    unmeasured = 0
    for folder in folders:
        # A run that broke wrote nothing: without this it would stand in the table as a clean one.
        if not (folder / "hits.csv").is_file():
            unmeasured += 1
            print(f"not measured: {folder.name}")
            continue
        slot, measured, here = read_run(folder)
        slots.setdefault(slot, set()).update(measured)
        found += [f for f in here if not is_known(f, known)]
    args.out.mkdir(parents=True, exist_ok=True)
    done: dict[str, Path] = {}
    pictures = {f: mark(args.runs, args.out, f, done) for f in found}
    with (args.out / "findings.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(Finding.__dataclass_fields__), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(asdict(f) | {"picture": pictures[f]} for f in found)
    (args.out / "drafts.json").write_text(json.dumps(drafts(found, pictures), ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out / "gallery.html").write_text(_page(slots, found, pictures), encoding="utf-8")
    print(f"{len(folders)} run folders, {unmeasured} not measured, {len(found)} new findings: {(args.out / 'gallery.html').as_posix()}")
    return 1 if found or unmeasured else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
