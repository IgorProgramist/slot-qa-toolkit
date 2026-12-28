"""Do the checks of screens, texts and recordings notice a planted error? One thing is spoiled, the check runs again.

    py -3.14 -I -X utf8 tools/test_cases/mutate.py      # writes tools/testdata/testing/mutation_checks.md

Only a slot the check passes on is spoiled. "Missed" is a blind spot of the check and is listed with the slot.
The work is done on a copy in a temporary folder: the recordings are only read. The round rules have their own
tool, round_checker/tamper.py.
"""

import json
import re
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_balance_display  # noqa: E402
import check_bet_limits  # noqa: E402
import check_bonus_pair  # noqa: E402
import check_files_missing  # noqa: E402
import check_gamble_text  # noqa: E402
import check_grammar_known  # noqa: E402
import check_holdwin  # noqa: E402
import check_lang_files  # noqa: E402
import check_lang_keys  # noqa: E402
import check_lang_numbers  # noqa: E402
import check_missed_wins  # noqa: E402
import check_paytable_text  # noqa: E402
import check_wild_multiplier  # noqa: E402
from kit import BASE, Result, Slot, safe, slots, steps_of  # noqa: E402
from round_checker.tamper import _spin_acks, tamper  # noqa: E402

Change = Callable[[Slot], "dict[Path, str | None] | None"]  # {file: new text, None = deleted}, or nothing to plant
NEEDED = ("frames.jsonl", "aria_snapshot.txt", "http_errors.txt")


@dataclass(frozen=True)
class Plant:
    what: str
    check: Callable[[Slot], Result]
    change: Change


def _lang_files(slot: Slot) -> list[tuple[str, Path]]:
    root = slot.base / "tools/testdata/testing" / "real_samples" / "lang" / slot.name
    return [(code, root / f"lang_{code}.json") for code in slot.langs if code != "en"]


def _dumped(texts: dict) -> str:
    return json.dumps(texts, ensure_ascii=False)


def drop_key(slot: Slot):
    for code, path in _lang_files(slot):
        if slot.langs[code]:
            return {path: _dumped(dict(list(slot.langs[code].items())[1:]))}
    return None


def drop_file(slot: Slot):
    files = _lang_files(slot)
    return {files[0][1]: None} if files else None


def _number_change(slot: Slot, pick: Callable[[str], bool], new: Callable[[str], str]):
    english = slot.langs.get("en", {})
    for code, path in _lang_files(slot):
        for key, text in slot.langs[code].items():
            for match in re.finditer(r"(?<![\d.,{])\d+(?![\d.,}])", str(text)):
                if key in english and match[0] in check_lang_numbers.numbers(english[key]) and pick(match[0]):
                    changed = str(text)[:match.start()] + new(match[0]) + str(text)[match.end():]
                    return {path: _dumped(slot.langs[code] | {key: changed})}
    return None


def other_number(slot: Slot):
    return _number_change(slot, lambda n: int(n) > check_lang_numbers.SPELLED, lambda n: str(int(n) + 1))


def small_number_lost(slot: Slot):
    return _number_change(slot, lambda n: int(n) <= check_lang_numbers.SPELLED, lambda n: "")


def lose_negation(slot: Slot):
    keys = [key for key, text in slot.langs.get("en", {}).items() if "not gambled" in str(text)]
    for code, path in _lang_files(slot):
        words = check_gamble_text.NEGATION.get(code)
        for key in keys:
            if words and key in slot.langs[code]:
                changed = re.sub(words, "", str(slot.langs[code][key]), flags=re.IGNORECASE)
                return {path: _dumped(slot.langs[code] | {key: changed})}
    return None


def _append(slot: Slot, codes: tuple[str, ...], phrase: str):
    for code, path in _lang_files(slot):
        if code in codes and slot.langs[code]:
            key, text = next(iter(slot.langs[code].items()))
            return {path: _dumped(slot.langs[code] | {key: f"{text} {phrase}"})}
    return None


def known_slip(slot: Slot):
    for code, phrases in check_grammar_known.WRONG.items():
        if change := _append(slot, (code,), phrases[0]):
            return change
    return None


def new_slip(slot: Slot):
    return _append(slot, ("es", "uk"), "los la de de")


def pays_from_other(slot: Slot):
    english = slot.langs.get("en", {})
    path = slot.base / "tools/testdata/testing" / "real_samples" / "lang" / slot.name / "lang_en.json"
    for key, text in english.items():
        if match := check_paytable_text.PAYS_FROM.search(str(text)):
            word = "two" if match[2] in ("three", "3") else "three"
            changed = str(text)[:match.start(2)] + word + str(text)[match.end(2):]
            return {path: _dumped(english | {key: changed})}
    for key, text in english.items():
        if match := check_paytable_text.PAYS_AS.search(str(text)):
            changed = str(text)[:match.start(2)] + "9" + str(text)[match.end(2):]
            return {path: _dumped(english | {key: changed})}
    return None


def refused_file(slot: Slot):
    if not slot.runs:
        return None
    path = slot.runs[-1] / "http_errors.txt"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    return {path: old + "403 https://cdn.example/planted.avif\n"}


def _screens(slot: Slot):
    for frames, exchanges in slot.recorded:
        aria = frames.parent / "aria_snapshot.txt"
        if aria.exists():
            yield aria, aria.read_text(encoding="utf-8"), exchanges


def _with_balance(text: str, match: re.Match, value: Decimal) -> str:
    return text[:match.start(1)] + f"{value:.2f}" + text[match.end(1):]


def screen_a_cent_more(slot: Slot):
    for aria, text, exchanges in _screens(slot):
        known = check_balance_display.stated(exchanges)
        for match in check_balance_display.SHOWN.finditer(text):
            value = check_balance_display.amount(match[1]) + Decimal("0.01")
            if value > Decimal("0.01") and value not in known:
                return {aria: _with_balance(text, match, value)}
    return None


def screen_never_updated(slot: Slot):
    """After the round the screen shows the balance it had before the win was credited."""
    for aria, text, exchanges in _screens(slot):
        at = text.rfind("## round over")
        last = check_balance_display.last_stated(exchanges)
        before = [b for b in check_balance_display.stated(exchanges) if last is not None and b < last]
        shown = list(check_balance_display.SHOWN.finditer(text, at)) if at >= 0 else []
        if shown and before:
            return {aria: _with_balance(text, shown[-1], max(before))}
    return None


def _spoil_round(slot: Slot, edit: Callable[[dict], bool]):
    """Change the answer of one spin in one recording; `edit` returns False when the round has nothing to spoil."""
    for frames in reversed(slot.frames):
        lines = frames.read_text(encoding="utf-8").splitlines()
        for number, prefix, body in _spin_acks(lines):
            if edit(body[0]["data"]):
                payload = prefix + json.dumps(body, ensure_ascii=False, separators=(",", ":"))
                lines[number] = json.dumps(json.loads(lines[number]) | {"payload": payload}, ensure_ascii=False)
                return {frames: "\n".join(lines) + "\n"}
    return None


def win_step_gone(slot: Slot):
    def edit(data: dict) -> bool:
        step = next((s for s in steps_of(data) if s.get("type") == "winInfo" and s.get("wins")), None)
        if step is None:
            return False
        data["round"]["state"].remove(step)
        return True
    return _spoil_round(slot, edit)


def respin_counter_off(slot: Slot):
    def edit(data: dict) -> bool:
        step = next((s for s in steps_of(data) if s.get("type") == "respin"), None)
        # check_holdwin reads only the answer that starts the bonus: a plant elsewhere would be a false blind spot.
        if step is None or not any(s.get("type") == "holdWinTrigger" for s in steps_of(data)):
            return False
        step["respins"] = step.get("respins", 0) + 1
        return True
    return _spoil_round(slot, edit)


def bet_over_the_limit(slot: Slot):
    def edit(data: dict) -> bool:
        data["bet"] = 1_000_000
        return True
    return _spoil_round(slot, edit)


def free_spins_never_end(slot: Slot):
    def edit(data: dict) -> bool:
        kinds = [s.get("type") for s in steps_of(data)]
        if "freeSpinEnd" not in kinds or "freeSpinTrigger" not in kinds or data.get("maxWinReached"):
            return False
        data["round"]["state"] = [s for s in steps_of(data) if s.get("type") != "freeSpinEnd"]
        return True
    return _spoil_round(slot, edit)


def free_spin_overpaid(slot: Slot):
    def edit(data: dict) -> bool:
        kinds = [s.get("type") for s in steps_of(data)]
        if "freeSpinTrigger" not in kinds:
            return False
        for step in steps_of(data)[kinds.index("freeSpinTrigger"):]:
            if step.get("type") == "winInfo" and step.get("wins"):
                step["wins"][0]["win"] = round(step["wins"][0]["win"] + 1, 2)
                return True
        return False
    return _spoil_round(slot, edit)


PLANTS = (
    Plant("баланс на екрані на 0.01 більший", check_balance_display.check, screen_a_cent_more),
    Plant("після раунду екран не оновив баланс", check_balance_display.check, screen_never_updated),
    Plant("зник крок виграшу у відповіді сервера", check_missed_wins.check, win_step_gone),
    Plant("виграш у фріспінах на 1.00 більший", check_wild_multiplier.check, free_spin_overpaid),
    Plant("фріспіни без кінця", check_bonus_pair.check, free_spins_never_end),
    Plant("лічильник респінів на 1 більший", check_holdwin.check, respin_counter_off),
    Plant("ставка понад ліміт", check_bet_limits.check, bet_over_the_limit),
    Plant("у записі з’явилась відмова файлу (403)", check_files_missing.check, refused_file),
    Plant("у перекладі інше число (понад 10)", check_lang_numbers.check, other_number),
    Plant("у перекладі зникло мале число (до 10)", check_lang_numbers.check, small_number_lost),
    Plant("у перекладі зникло заперечення заборони", check_gamble_text.check, lose_negation),
    Plant("у перекладі бракує ключа", check_lang_keys.check, drop_key),
    Plant("немає файлу мови", check_lang_files.check, drop_file),
    Plant("відома граматична помилка (зі списку)", check_grammar_known.check, known_slip),
    Plant("нова граматична помилка (поза списком)", check_grammar_known.check, new_slip),
    Plant("текст: платить з іншої кількості", check_paytable_text.check, pays_from_other),
)


def copy(slot: Slot, base: Path) -> Slot:
    """What the checks read of one slot, at the same places under another base."""
    files = [run / name for run in slot.runs for name in NEEDED]
    files += sorted((slot.base / "tools/testdata/testing" / "real_samples" / "lang" / slot.name).glob("lang_*.json"))
    for path in files:
        if path.is_file():
            target = base / path.relative_to(slot.base)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    return Slot(slot.name, base)


def run(plants, chosen: list[Slot], limit: int = 3) -> list[dict]:
    """One row per plant: in how many slots it was planted (at most `limit`), in how many caught, where not."""
    rows = [{"what": plant.what, "tried": 0, "caught": 0, "missed_in": ""} for plant in plants]
    for slot in chosen:
        if all(row["tried"] >= limit for row in rows):
            break
        with tempfile.TemporaryDirectory() as scratch:
            clean = copy(slot, Path(scratch))
            baseline: dict = {}
            for row, plant in zip(rows, plants):
                if row["tried"] >= limit:
                    continue
                if plant.check not in baseline:
                    baseline[plant.check] = safe(plant.check, clean).status
                if baseline[plant.check] != "pass":
                    continue
                changes = plant.change(Slot(slot.name, clean.base))
                if not changes:
                    continue
                kept = {path: path.read_bytes() if path.exists() else None for path in changes}
                try:
                    for path, text in changes.items():
                        if text is None:
                            path.unlink()
                        else:
                            path.write_text(text, encoding="utf-8")
                    result = safe(plant.check, Slot(slot.name, clean.base))
                    if result.fact.startswith(("the check crashed", "ConfigError:")):  # it judged nothing: not a blind spot
                        raise RuntimeError(f"{plant.what} on {slot.name}: {result.fact}")
                    caught = result.status == "fail"
                finally:
                    for path, data in kept.items():
                        if data is None:
                            path.unlink(missing_ok=True)
                        else:
                            path.write_bytes(data)
                row["tried"] += 1
                row["caught"] += caught
                if not caught:
                    row["missed_in"] = ", ".join(filter(None, [row["missed_in"], slot.name]))
    return rows


def table(rows: list[dict]) -> str:
    total, caught = sum(r["tried"] for r in rows), sum(r["caught"] for r in rows)
    lines = [f"# Помилки, підсаджені навмисно: спіймано {caught} з {total}", "",
             "Копія записів псується в одному місці та перевірка запускається ще раз. Псується лише слот, на якому перевірка",
             "проходила. «Не спіймано» це сліпа зона перевірки, а не дефект гри. Перевірки раундів мають свій інструмент",
             "`round_checker/tamper.py`. Відтворити: `py -3.14 -I -X utf8 tools/test_cases/mutate.py`.", "",
             "| Що зіпсували | Спіймано | Не спіймано на |", "|---|---|---|"]
    lines += [f"| {r['what']} | {r['caught']} з {r['tried']} | {r['missed_in'] or ('не було де' if not r['tried'] else '')} |"
              for r in rows]
    return "\n".join(lines) + "\n"


PLANTED = Path(__file__).resolve().parents[1] / "pipeline_build" / "planted.json"


def round_rows() -> list[dict]:
    """The errors planted in rounds, on the recordings and in the words of the full report: one count, two documents."""
    words = json.loads((BASE / "tools/testdata/deployment/report/reports/report_content.json").read_text(encoding="utf-8"))["tamper"]
    return [{"what": words["names"][row["what"]], "tried": row["tried"], "caught": row["caught"]}
            for row in tamper([BASE / path for path in words["captures"]])]


def main() -> int:
    rows = run(PLANTS, slots())
    PLANTED.write_text(json.dumps({"rounds": round_rows(), "checks": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    text = table(rows)
    (BASE / "tools/testdata/testing" / "mutation_checks.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
