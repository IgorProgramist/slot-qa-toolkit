"""Every balance the screen showed (the accessibility text of a recording) is a balance the server stated.

    py -3.14 -I tools/test_cases/<this file>      # every slot; exit 1 when one fails
"""

import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import Result, Slot, answer, run_one  # noqa: E402

BUG = "generic"

# The label as the game writes it in the recordings (en, es, uk and ru, hy) and the ka and he words.
SHOWN = re.compile(r"(?:balance|saldo|баланс|ՀԱՇՎԵԿՇԻՌ|ბალანსი|יתרה)\s+(\d(?:[\d.,\u00a0\u202f ]*\d)?)\s*USD", re.IGNORECASE)


def amount(shown: str) -> Decimal:
    text = re.sub(r"[ \u00a0\u202f]", "", shown)
    if re.search(r",\d{1,2}$", text):  # a decimal comma
        return Decimal(text.replace(".", "").replace(",", "."))
    return Decimal(text.replace(",", ""))


def stated(exchanges: list) -> set[Decimal]:
    """The balance of every answer, and for a spin the balance once its win is credited."""
    balances = set()
    for exchange in exchanges:
        data = answer(exchange)
        player = data.get("player") if data else None
        if not isinstance(player, dict) or player.get("balance") is None:
            continue
        balance = Decimal(str(player["balance"]))
        balances.add(balance)
        if exchange.request.event == "spin" and data.get("win") is not None:
            balances.add(balance + Decimal(str(data["win"])))
    return balances


def last_stated(exchanges: list) -> Decimal | None:
    """The balance the server ended on: of its last answer, with the win of a spin credited."""
    last = None
    for exchange in exchanges:
        data = answer(exchange)
        player = data.get("player") if data else None
        if isinstance(player, dict) and player.get("balance") is not None:
            win = data.get("win") if exchange.request.event == "spin" else None
            last = Decimal(str(player["balance"])) + Decimal(str(win or 0))
    return last


def stale_after_round(text: str, exchanges: list) -> str:
    """What the screen showed once the round was over, when it is not the balance the server ended on."""
    over = [block for block in re.split(r"(?m)^## ", text) if block.startswith("round over")]
    shown = SHOWN.findall(over[-1]) if over else []
    last = last_stated(exchanges)
    return shown[-1] if shown and last is not None and amount(shown[-1]) not in (0, last) else ""


def check(slot: Slot) -> Result:
    shown = right = 0
    wrong, first = [], None
    for frames, exchanges in slot.recorded:
        aria = frames.parent / "aria_snapshot.txt"
        if not aria.exists():
            continue
        known = stated(exchanges)
        page = aria.read_text(encoding="utf-8")
        if (old := stale_after_round(page, exchanges)) and amount(old) in known:
            first = first or aria
            wrong.append(f"{frames.parent.name}: after the round the screen still shows {old}")
        for text in SHOWN.findall(page):
            if not amount(text):  # the screen shows 0 until the game has its balance
                continue
            shown += 1
            if amount(text) in known:
                right += 1
            else:
                first = first or aria
                wrong.append(f"{frames.parent.name}: the screen shows {text}")
    if not shown:
        return Result("not_run", "no recording holds a balance read from the screen")
    if wrong:
        return Result("fail", f"{len(wrong)} of {shown} shown balances do not match the server: {'; '.join(sorted(set(wrong))[:3])}",
                      slot.relative(first))
    return Result("pass", f"{right} of {shown} shown balances are balances the server stated", slot.evidence)


if __name__ == "__main__":
    sys.exit(run_one(check))
