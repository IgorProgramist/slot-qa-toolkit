"""The status of one test case of one slot: a screen verdict for its key, else the case's own check, else not_run.

Every pass says how many observations stand behind it. A case that needs a press or a screen is never passed by a
recording: a recorded bet does not show where the bet buttons stop.
"""

from __future__ import annotations

import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_balance_chain  # noqa: E402
import check_lang_files  # noqa: E402
import check_lang_keys  # noqa: E402
from kit import Result, Slot, config_of, safe, spin_answers, steps_of  # noqa: E402
from screen_verdicts import Verdict  # noqa: E402
from common.verdicts import Verdict as Checked  # noqa: E402
from config_check.facts import check_observed_wins  # noqa: E402

PRESS = "потрібна дія в грі, у записах її нема"
SCREEN = "потрібен екран, вердикта ще нема"
REASONS = {
    "bet_limits": "потрібно дійти кнопками до межі: записана ставка її не доводить",
    "layout": SCREEN, "display": SCREEN, "lines": SCREEN, "win_cap": SCREEN, "symbols": SCREEN, "devtools": SCREEN,
    "rules": SCREEN, "history": PRESS, "autoplay": PRESS, "turbo": PRESS, "sound": PRESS, "reconnect": PRESS,
}
DEFAULT_REASON = "у записах цього нема"

PAYTABLE = re.compile(r"settings\.paytable\.([^.;]+)\.(\d+)")
BUY = re.compile(r"modes\.([^.;]+)\.cost")
SPINS = re.compile(r"bonusGames\.(spins|retrigger)\.(\d+)")


def _counted(seen: int, wrong: list[str], what: str, slot: Slot) -> Result:
    if not seen:
        return Result("not_run", f"{what} у записах нема")
    if wrong:
        return Result("fail", f"{len(wrong)} з {seen}: {'; '.join(wrong[:3])}", slot.evidence)
    return Result("pass", f"{seen} спостережень, розбіжностей нема", slot.evidence)


def _paytable(slot: Slot, symbol: str, kind: int) -> Result:
    seen, wrong = 0, []
    for frames, exchanges in slot.recorded:
        config = config_of(exchanges)
        if config is None:
            continue
        spins = [e for e in exchanges if e.request.event == "spin" and e.ack is not None]
        for finding in check_observed_wins(spins, config):
            if finding.id.startswith(f"WIN {symbol}x{kind} ") and finding.verdict is not Checked.NOT_OBSERVED:
                seen += 1
                if finding.verdict is Checked.MISMATCH:
                    wrong.append(f"{frames.parent.name}: {finding.actual} замість {finding.expected}")
    return _counted(seen, wrong, f"виграшу {kind} × {symbol}, який можна перерахувати,", slot)


def _buy(slot: Slot, mode: str) -> Result:
    seen, wrong = 0, []
    for frames, exchanges in slot.recorded:
        config = config_of(exchanges)
        for data in spin_answers(exchanges):
            if config is None or str(data.get("mode")) != mode or mode not in config.buy:
                continue
            seen += 1
            price = Decimal(str(data.get("bet"))) * config.buy[mode]
            if Decimal(str(data.get("stake"))) != price:
                wrong.append(f"{frames.parent.name}: списано {data.get('stake')} замість {price}")
    return _counted(seen, wrong, f"покупки {mode}", slot)


def _free_spins(slot: Slot, table: str, scatters: int) -> Result:
    seen, wrong = 0, []
    for frames, exchanges in slot.recorded:
        config = config_of(exchanges)
        if config is None:
            continue
        stated = (config.free_spins if table == "spins" else config.retrigger).get(scatters)
        kind = "freeSpinTrigger" if table == "spins" else "freeSpinRetrigger"
        for data in spin_answers(exchanges):
            total = 0
            for step in steps_of(data):
                if step.get("type") not in ("freeSpinTrigger", "freeSpinRetrigger"):
                    continue
                added = (step.get("totalFs") or 0) - total
                total = step.get("totalFs") or total
                if step["type"] == kind and len(step.get("positions") or []) == scatters:
                    seen += 1
                    if added != stated:
                        wrong.append(f"{frames.parent.name}: {added} фріспінів замість {stated}")
    return _counted(seen, wrong, f"{'запуску' if table == 'spins' else 'ретригера'} з {scatters} скатерами", slot)


def _localisation(slot: Slot) -> Result:
    files, keys = safe(check_lang_files.check, slot), safe(check_lang_keys.check, slot)
    failed = [r for r in (files, keys) if r.status == "fail"]
    if failed:
        return Result("fail", "; ".join(r.fact for r in failed), failed[0].evidence)
    if files.status != "pass" or keys.status != "pass":
        return Result("not_run", f"{files.fact}; {keys.fact}")
    return Result("not_run", "файли та ключі на місці; обрізання тексту перевіряється на екрані")


def case_status(case: dict, slot: Slot, verdicts: list[Verdict]) -> Result:
    for verdict in verdicts:
        if verdict.slot == slot.name and verdict.case_key == case["key"]:
            return Result(verdict.status, verdict.fact, verdict.picture)
    feature, source = case["feature"], case["requirement_source"]
    if feature == "balance" and source == "REL-1.4":
        return safe(check_balance_chain.check, slot)
    if feature == "paytable" and (found := PAYTABLE.search(source)):
        return safe(lambda s: _paytable(s, found[1], int(found[2])), slot)
    if feature == "buy_bonus" and (found := BUY.search(source)):
        return safe(lambda s: _buy(s, found[1]), slot)
    if feature == "free_spins" and (found := SPINS.search(source)):
        return safe(lambda s: _free_spins(s, found[1], int(found[2])), slot)
    if feature == "localisation":
        return _localisation(slot)
    return Result("not_run", REASONS.get(feature, DEFAULT_REASON))
