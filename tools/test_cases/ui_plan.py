"""The queue of the UI checks for night_queue, only as wide as asked: which checks, slots, languages and screen shapes.

    py -3.14 -I -X utf8 tools/test_cases/ui_plan.py --out <dir> [--what matrix,screens] [--on phone,desktop]
        [--slot slot_milk,slot_glifo] [--lang es | en,es | all] [--shapes 16x10,360x703] [--config <file.json>]

matrix: the game at every screen size (window_matrix.mjs --game; English). screens: every screen of the game in a
language (screens.mjs). gallery: up to 10 pictures of different states per cell (screens.mjs --gallery), phones
first, then four computer sizes of every slot and every language at 1280x720, into <dir>/games/<slot>/<cell> and
<dir>/languages/<lang>/<slot>. No --slot means all 12 slots. The config file holds the same choices as keys what, on, slots,
langs, shapes; a flag wins over the file. Writes <dir>/jobs.jsonl and prints the command that runs it. Exit 0, or 2 for a
choice that does not exist (nothing written).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from common.pacing import PAUSE_S  # noqa: E402
from locale_check.all_slots import LANGUAGES  # noqa: E402
from qa_tools.new_slot import HALT  # noqa: E402

QUEUE = "tools/run_queue/night_queue.py"  # from the package root
ALLOWED = {"what": ("matrix", "screens", "gallery"), "on": ("phone", "desktop")}
CELLS = {"16x9": "1920x1080", "16x10": "1280x800", "4x3": "1024x768", "3x4": "768x1024"}
LANGUAGE_WINDOW = "1280x720"
DEFAULTS: dict[str, list[str]] = {"what": ["matrix", "screens"], "on": ["phone", "desktop"], "slots": [], "langs": ["en"], "shapes": []}
SHAPE = re.compile(r"\d+[x:]\d+")


def slot_urls() -> dict[str, str]:
    listed = json.loads((TOOLS / "ws_capture" / "slots.public.json").read_text(encoding="utf-8"))["slots"]
    return {entry["slug"]: entry["url"] for entry in listed}


def _items(value: str | list[str]) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()] if isinstance(value, str) else list(value)


def choose(flags: dict[str, str | None], config: Path | None) -> dict[str, list[str]]:
    """The defaults, then the config file, then the flags; a name that does not exist raises ValueError."""
    chosen = dict(DEFAULTS)
    if config:
        given = json.loads(config.read_text(encoding="utf-8"))
        if unknown := sorted(set(given) - set(DEFAULTS)):
            raise ValueError(f"unknown keys in {config.name}: {', '.join(unknown)}")
        chosen |= {key: _items(value) for key, value in given.items()}
    chosen |= {key: _items(value) for key, value in flags.items() if value is not None}
    # A gallery without a named language is all of them.
    if "gallery" in chosen["what"] and chosen["langs"] == DEFAULTS["langs"] and flags.get("langs") is None:
        chosen["langs"] = ["all"]
    if chosen["langs"] == ["all"]:
        chosen["langs"] = list(LANGUAGES)
    chosen["slots"] = chosen["slots"] or list(slot_urls())
    known = ALLOWED | {"slots": tuple(slot_urls()), "langs": LANGUAGES}
    for key, names in known.items():
        if unknown := [item for item in chosen[key] if item not in names]:
            raise ValueError(f"no such {key}: {', '.join(unknown)}")
    if unknown := [shape for shape in chosen["shapes"] if not SHAPE.fullmatch(shape)]:
        raise ValueError(f"a shape is 16x10 or 360x703, not {', '.join(unknown)}")
    return chosen


def _job(job_id: str, tool: str, url: str, out: Path, extra: list[str]) -> dict:
    argv = ["node", (TOOLS / "ws_capture" / tool).as_posix(), "--page-url", url, "--out", (out / job_id).as_posix(), *extra]
    return {"id": job_id, "argv": argv, "retries": 0, "once": True, "stall_s": 150, "timeout_s": 900, "pause_s": PAUSE_S}


def gallery_jobs(chosen: dict[str, list[str]], out: Path) -> list[dict]:
    """Phones first, then the computer cells, then the languages. A walk takes minutes: longer limits."""
    urls = slot_urls()
    wanted = []
    if "phone" in chosen["on"]:
        wanted += [(f"gallery_{slot}_mobile", slot, f"games/{slot}/mobile", ["--android", "portrait"]) for slot in chosen["slots"]]
    if "desktop" in chosen["on"]:
        wanted += [(f"gallery_{slot}_{cell}", slot, f"games/{slot}/{cell}", ["--viewport", size])
                   for slot in chosen["slots"] for cell, size in CELLS.items()]
        wanted += [(f"gallery_{lang}_{slot}", slot, f"languages/{lang}/{slot}", ["--lang", lang, "--viewport", LANGUAGE_WINDOW])
                   for lang in chosen["langs"] for slot in chosen["slots"]]
    found = []
    for job_id, slot, folder, extra in wanted:
        argv = ["node", (TOOLS / "ws_capture" / "screens.mjs").as_posix(), "--page-url", urls[slot],
                "--out", (out / folder).as_posix(), "--gallery", *extra]
        found.append({"id": job_id, "argv": argv, "retries": 0, "once": True, "stall_s": 600, "timeout_s": 1200, "pause_s": PAUSE_S})
    return found


def jobs(chosen: dict[str, list[str]], out: Path) -> list[dict]:
    urls, found = slot_urls(), []
    if "gallery" in chosen["what"]:
        found += gallery_jobs(chosen, out)
    shapes = ["--shapes", ",".join(chosen["shapes"])] if chosen["shapes"] else []
    for slot in chosen["slots"]:
        if "matrix" in chosen["what"]:
            for on in chosen["on"]:
                extra = ["--game", *(["--phone"] if on == "phone" else []), *shapes]
                found.append(_job(f"{slot}_{on}", "window_matrix.mjs", urls[slot], out, extra))
        if "screens" in chosen["what"]:
            found += [_job(f"screens_{slot}_{lang}", "screens.mjs", urls[slot], out, ["--lang", lang]) for lang in chosen["langs"]]
    return found


def command(out: Path) -> str:
    return (f'py -3.14 -X utf8 {QUEUE} "{(out / "jobs.jsonl").as_posix()}" "{(out / "ledger.jsonl").as_posix()}" '
            f'--logs "{(out / "logs").as_posix()}" --stop-file "{(out / "STOP").as_posix()}" --halt-on "{HALT}"')


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="ui_plan.py")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--config", type=Path)
    for flag, key in (("--what", "what"), ("--on", "on"), ("--slot", "slots"), ("--lang", "langs"), ("--shapes", "shapes")):
        parser.add_argument(flag, dest=key)
    args = vars(parser.parse_args(argv))
    out, config = args.pop("out").resolve(), args.pop("config")
    try:
        found = jobs(choose(args, config), out)
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    (out / "jobs.jsonl").write_text("".join(json.dumps(job, ensure_ascii=False) + "\n" for job in found), encoding="utf-8")
    print(f"{len(found)} jobs. Run from the package root:\n{command(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
