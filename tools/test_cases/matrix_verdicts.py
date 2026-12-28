"""The sound_window verdicts (BUG-07) of every slot, from its window matrix, each with its picture.

    py -3.14 -I tools/test_cases/<this file>      # writes them into screen_verdicts.csv, other rows stay

A slot without a matrix, a picture or a measured button gets no row: nothing seen is never a pass.
"""

from __future__ import annotations

import csv
import io
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import BASE, slots  # noqa: E402
from screen_verdicts import FILE, Verdict  # noqa: E402
from testcase_gen.generate import generate_cases  # noqa: E402

PICTURES = Path("tools/testdata/testing") / "test_cases" / "pictures"
RUNS = BASE / "tools/testdata/testing" / "all_slots_2026-12-23"
LANDSCAPE = "REL-10.2|812x375"


def verdicts(runs: Path, base: Path, keys: dict[str, str]) -> list[dict]:
    """One row per slot of `keys` that has a matrix with rows and a picture."""
    found = []
    for slot, key in keys.items():
        folder = Path(runs) / slot / "matrix"
        table, shot = folder / "matrix.csv", folder / "phone_landscape.png"
        if not table.is_file() or not shot.is_file():
            continue
        with table.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            continue
        sizes = {row["size"] for row in rows}
        hidden = sorted({row["size"] for row in rows if row["on_screen"] != "true"})
        picture = PICTURES / f"{slot}_sound_window.png"
        (Path(base) / PICTURES).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(shot, Path(base) / picture)
        fact = (f"кнопки вікна звуку за екраном: {', '.join(hidden)}" + ("" if "phone_812x375" in sizes else "; саме 812×375 окремо не міряли") if hidden
                else f"кнопки вікна звуку на екрані на {len(sizes)} розмірах із {len(sizes)}")
        found.append({"slot": slot, "check": "sound_window", "case_key": key, "bug": "BUG-07",
                      "status": "fail" if hidden else "pass", "fact": fact, "picture": picture.as_posix()})
    return found


def write(rows: list[dict], out: Path) -> Path:
    """The new rows replace the old rows of their slot and check; every other row stays."""
    out = Path(out)
    kept = []
    if out.exists():
        with out.open(encoding="utf-8-sig", newline="") as handle:
            replaced = {(row["slot"], row["check"]) for row in rows}
            kept = [row for row in csv.DictReader(handle) if (row["slot"], row["check"]) not in replaced]
    # The whole text first, then one rename: a row the writer refuses leaves the old file as it was.
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=list(Verdict.__dataclass_fields__), lineterminator="\n")
    writer.writeheader()
    writer.writerows(kept + rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    fresh = out.with_name(out.name + ".new")
    fresh.write_text(text.getvalue(), encoding="utf-8-sig", newline="")
    fresh.replace(out)
    return out


def landscape_keys() -> dict[str, str]:
    """{slot: key of its landscape phone case}."""
    keys = {}
    for slot in slots():
        if slot.data is None:
            continue
        made = generate_cases(slot.name, slot.data, slot.langs.get("en"), sorted(slot.langs))
        keys[slot.name] = next(case["key"] for case in made if LANDSCAPE in case["key"])
    return keys


def main(argv: list[str] = ()) -> int:
    found = verdicts(Path(argv[0]) if argv else RUNS, BASE, landscape_keys())
    for row in found:
        print(f"{row['slot']:26} {row['status']:5} {row['fact']}")
    if not found:
        print("no matrix with a picture: nothing written")
        return 2
    print(write(found, BASE / FILE))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
