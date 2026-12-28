"""What changed in the game since the last look: build, config and language files of every slot (F03 tool 8).

    py -3.14 -I tools/qa_tools/watch.py save       # remember what the newest recordings and language files say
    py -3.14 -I tools/qa_tools/watch.py compare    # name what differs, exit 1 when something does

It reads what is on disk and asks the game nothing: record or fetch first (locale_check/all_slots.py), then compare.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS / "test_cases"))
sys.path.insert(0, str(TOOLS))

from kit import BASE, slots  # noqa: E402

SAVED = BASE / "tools/testdata/testing" / "game_prints.json"


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def fingerprints() -> dict[str, dict[str, str]]:
    found = {}
    for slot in slots():
        game = (slot.data or {}).get("game", {})
        math = game.get("math", {})
        found[slot.name] = {"build": f"{math.get('version', '')}/{math.get('build', '')}" if math else "",
                            "game": _hash(game) if game else "",
                            **{f"lang_{code}": _hash(texts) for code, texts in slot.langs.items()}}
    return found


def changes(old: dict, new: dict) -> list[str]:
    found = []
    for slot in sorted(old.keys() | new.keys()):
        if slot not in new:
            found.append(f"{slot}: gone")
        elif slot not in old:
            found.append(f"{slot}: new")
        else:
            found += [f"{slot}: {key} {old[slot].get(key, 'none')} -> {new[slot].get(key, 'none')}"
                      for key in sorted(old[slot].keys() | new[slot].keys()) if old[slot].get(key) != new[slot].get(key)]
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["save"]:
        if SAVED.exists():  # the prints being replaced are what the last compare was held against
            SAVED.replace(SAVED.with_name(SAVED.stem + ".prev.json"))
        SAVED.write_text(json.dumps(fingerprints(), indent=1), encoding="utf-8")
        print(SAVED)
        return 0
    if args == ["compare"] and SAVED.exists():
        found = changes(json.loads(SAVED.read_text(encoding="utf-8")), fingerprints())
        print("\n".join(found) or "nothing changed")
        return 1 if found else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
