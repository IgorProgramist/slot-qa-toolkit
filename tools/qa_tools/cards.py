"""The card of every bug, written from the one record the report is built from (F03 tool 3).

    py -3.14 -I tools/qa_tools/cards.py      # writes testdata/testing/cards_uk.md: title and text of each Trello card

The card is pasted or sent to Trello by hand or by the assistant; the words are never typed twice.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from report_build.full import _bonus_stats, _captures  # noqa: E402

BASE = TOOLS.parent
CONTENT = BASE / "testdata/deployment" / "report" / "reports" / "report_content.json"


FIX = (("Припущення щодо виправлення", "fix"), ("Як перевірити фікс", "verify_fix"))


def card(bug: dict, numbers: dict) -> tuple[str, str]:
    def fill(text: str) -> str:
        for key, value in numbers.items():
            text = text.replace("{" + key + "}", str(value))
        if left := re.search(r"\{[a-z_]+\}", text):
            raise ValueError(f"{bug['id']}: nothing fills {left[0]}")
        return text

    steps = "\n".join(f"{number}. {fill(step)}" for number, step in enumerate(bug["steps"], start=1))
    text = (f"**Середовище:** {bug.get('environment', 'демо')}\n\n**Кроки:**\n{steps}\n\n"
            f"**Очікували:** {fill(bug['expected'])}\n\n**Отримали:** {fill(bug['actual'])}\n\n"
            + "".join(f"**{label}:** {fill(bug[key])}\n\n" for label, key in FIX if bug.get(key))
            + f"**Стан:** {fill(bug['status'])}")
    return f"{bug['id']} [{bug['severity'].split()[0]}] {bug['title']}", text


def main() -> int:
    content = json.loads(CONTENT.read_text(encoding="utf-8"))
    stats = {slot["slug"]: _bonus_stats(_captures(slot["captures"], BASE)) for slot in content["slots"]}
    out = BASE / "testdata/testing" / "cards_uk.md"
    found = [card(bug, stats.get(bug.get("slot"), {})) for bug in content["bugs"]]
    out.write_text("\n\n".join(f"## {name}\n\n{text}" for name, text in found) + "\n", encoding="utf-8")
    print(out, len(found), "cards")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
