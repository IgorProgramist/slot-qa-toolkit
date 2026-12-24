"""Does the check notice a planted error? One number of a copied recording is changed, the whole check is run again.

    py -3.14 -I TOOLS/round_checker/tamper.py <frames.jsonl>...

"Caught" = the changed copy has a mismatch the recording did not have. What is never caught is a blind spot of the
check and is printed too. The recordings are only read; the copies live in a temporary folder.
"""

import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from common.verdicts import Verdict  # noqa: E402
from run_slice import analyse  # noqa: E402


def _steps(data: dict, kind: str) -> list[dict]:
    return [s for s in data.get("round", {}).get("state", []) if isinstance(s, dict) and s.get("type") == kind]


def _win_more(data: dict) -> bool:
    data["win"] = round(data["win"] + 0.1, 2)
    return True


def _stake_twice(data: dict) -> bool:
    data["stake"] = data["stake"] * 2
    return True


def _balance_less(data: dict) -> bool:
    data["player"]["balance"] = round(data["player"]["balance"] - 0.5, 2)
    return True


def _step_win_more(data: dict) -> bool:
    for step in _steps(data, "winInfo"):
        step["wins"][0]["win"] = round(step["wins"][0]["win"] + 0.1, 2)
        step["totalWin"] = round(step["totalWin"] + 0.1, 2)
        return True
    return False


def _step_gone(data: dict) -> bool:
    for step in _steps(data, "winInfo"):
        data["round"]["state"].remove(step)
        return True
    return False


def _win_gone_everywhere(data: dict) -> bool:
    """A base round whose only win is removed from the steps and from the payout: the server "forgot" it."""
    steps = _steps(data, "winInfo")
    if len(steps) != 1 or _steps(data, "freeSpinTrigger") or data["win"] == 0:
        return False
    data["round"]["state"].remove(steps[0])
    for step in data["round"]["state"]:
        for key in ("amount", "win", "totalWin"):
            if key in step:
                step[key] = 0
    data["win"], data["round"]["multiplier"] = 0, 0  # the ACK balance is from before the win is credited: unchanged
    return True


def _free_spins_more(data: dict) -> bool:
    for step in _steps(data, "freeSpinTrigger"):
        step["totalFs"] += 1
        return True
    return False


def _bet_ten_times(data: dict) -> bool:
    """A consistent lie: the server takes and pays ten times the asked bet; only the request shows it."""
    extra = data["stake"] * 9
    for key in ("bet", "stake", "win"):
        data[key] = round(data[key] * 10, 2)
    for step in data["round"]["state"]:
        for key in ("amount", "win", "totalWin"):
            if key in step:
                step[key] = round(step[key] * 10, 2)
        for win in step.get("wins") or []:
            win["win"] = round(win["win"] * 10, 2)
    data["player"]["balance"] = round(data["player"]["balance"] - extra, 2)
    return True


def _paid(data: dict, win: float) -> None:
    """Make the answer's totals agree with a changed payout."""
    data["win"] = round(win, 2)
    data["round"]["multiplier"] = round(win / data["bet"], 4)


def _step_total_more(data: dict) -> bool:
    step = next((s for s in _steps(data, "winInfo") if s.get("wins")), None)
    if step is None or data.get("maxWinReached"):
        return False
    step["totalWin"] = round(step["totalWin"] + 5, 2)
    for final in _steps(data, "finalWin"):
        final["amount"] = round(final["amount"] + 5, 2)
    _paid(data, data["win"] + 5)
    return True


def _bonus_gone(data: dict) -> bool:
    """The trigger and everything after it vanish and the totals agree: only the scatter count on the board can tell."""
    state = data["round"].get("state") or []
    at = next((i for i, s in enumerate(state) if s.get("type") == "freeSpinTrigger"), None)
    if at is None:
        return False
    kept = state[:at]
    total = sum(s["totalWin"] for s in kept if s.get("type") == "winInfo")
    data["round"]["state"] = [*kept, {"index": at, "type": "finalWin", "amount": round(total, 2)}]
    _paid(data, total)
    return True


MUTATIONS: tuple[tuple[str, Callable[[dict], bool]], ...] = (
    ("win in the answer +0.10", _win_more),
    ("stake twice as large", _stake_twice),
    ("balance 0.50 lower", _balance_less),
    ("one win of a step +0.10, with its total", _step_win_more),
    ("a win step missing", _step_gone),
    ("a win missing from the steps and from the payout", _win_gone_everywhere),
    ("free spin total +1", _free_spins_more),
    ("bet, stake and win ten times larger than asked", _bet_ten_times),
    ("a step total +5.00, its own wins unchanged", _step_total_more),
    ("a triggered bonus that never starts", _bonus_gone),
)
# These move money, so every later balance would give them away: such a copy ends before the next bet.
_CUT_AFTER = (_win_gone_everywhere, _bet_ten_times, _step_total_more, _bonus_gone)


def _before_the_next_spin(lines: list[str], number: int) -> list[str]:
    """A forgotten win would lower every later balance too, so a copy with one ends before the next bet."""
    later = (i for i in range(number + 1, len(lines)) if '\\"spin\\"' in lines[i] and json.loads(lines[i])["dir"] == "out")
    return lines[: next(later, len(lines))]


def _mismatches(path: Path) -> set[str]:
    """Which rows mismatch: a planted error may also remove real mismatches, so a count would hide the new one."""
    findings, _, _ = analyse(path)
    return {f.id for f in findings if f.verdict is Verdict.MISMATCH}


def _spin_acks(lines: list[str]) -> list[tuple[int, str, list]]:
    """(line number, payload prefix, parsed body) of every answered spin."""
    found = []
    for number, line in enumerate(lines):
        payload = json.loads(line)["payload"]
        if not payload.startswith("43") or '"event":"spin"' not in payload:
            continue
        cut = payload.index("[")
        body = json.loads(payload[cut:])
        if isinstance(body[0], dict) and isinstance(body[0].get("data"), dict) and "round" in body[0]["data"]:
            found.append((number, payload[:cut], body))
    return found


def tamper(captures: list[Path], limit: int = 3) -> list[dict]:
    """One row per mutation: in how many rounds it could be planted (at most `limit` per recording) and was caught."""
    rows = [{"what": label, "tried": 0, "caught": 0} for label, _ in MUTATIONS]
    with tempfile.TemporaryDirectory() as scratch:
        for capture in captures:
            lines = Path(capture).read_text(encoding="utf-8").splitlines()
            baseline = _mismatches(Path(capture))
            spins = _spin_acks(lines)
            copy = Path(scratch) / "frames.jsonl"
            for row, (_, mutate) in zip(rows, MUTATIONS):
                planted = 0
                for number, prefix, body in spins:
                    if planted == limit:
                        break
                    changed = json.loads(json.dumps(body))
                    if not mutate(changed[0]["data"]):
                        continue
                    planted += 1
                    frame = json.loads(lines[number]) | {"payload": prefix + json.dumps(changed, ensure_ascii=False, separators=(",", ":"))}
                    changed_lines = [*lines[:number], json.dumps(frame, ensure_ascii=False), *lines[number + 1:]]
                    before = baseline
                    if mutate in _CUT_AFTER:
                        changed_lines = _before_the_next_spin(changed_lines, number)
                        # compared with the recording cut at the same place, not with the whole of it
                        copy.write_text("\n".join(_before_the_next_spin(lines, number)) + "\n", encoding="utf-8")
                        before = _mismatches(copy)
                    copy.write_text("\n".join(changed_lines) + "\n", encoding="utf-8")
                    row["caught"] += bool(_mismatches(copy) - before)
                row["tried"] += planted
    return rows


def main(argv: list[str] | None = None) -> int:
    paths = [Path(p) for p in (sys.argv[1:] if argv is None else argv)]
    if not paths:
        print("usage: tamper.py <frames.jsonl>...", file=sys.stderr)
        return 2
    for row in tamper(paths):
        print(f"{row['what']}: caught {row['caught']} of {row['tried']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
