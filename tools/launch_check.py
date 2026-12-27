"""What a run through the demo's Launch settings showed: currency, free bets, balance, the bet list.

    py -3.14 -I -X utf8 tools/launch_check.py <folder of runs>     # exit 1: a balance is wrong, 2: nothing to read

Each run is a sub-folder with frames.jsonl, made by ws_capture/launch.mjs.
"""

import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.frames import read_frames  # noqa: E402
from common.verdicts import Verdict  # noqa: E402
from frame_decoder.decoder import decode_all, pair_acks  # noqa: E402
from run_slice import analyse  # noqa: E402


@dataclass(frozen=True)
class Summary:
    currency: str
    free_bets: int
    free_won: Decimal
    paid_spins: int
    wrong: list[str]
    default_bet: Decimal
    min_bet: Decimal
    lowest_listed: Decimal
    default_listed: bool


def _data(exchange) -> dict | None:
    if exchange.ack is None or not isinstance(exchange.ack.data, list) or not exchange.ack.data:
        return None
    data = exchange.ack.data[0].get("data") if isinstance(exchange.ack.data[0], dict) else None
    return data if isinstance(data, dict) else None


def summary(frames_path: Path) -> Summary:
    """The currency and the bet list are those of the last start of the game: the one after Apply and restart."""
    exchanges = pair_acks(decode_all(read_frames(frames_path)))
    game = [d["game"] for e in exchanges if e.request.event == "initial_state" and (d := _data(e))][-1]
    limits = game["betLimits"]
    rounds = [d for e in exchanges if e.request.event == "spin" and (d := _data(e)) and d.get("round")]
    free = [d for d in rounds if d.get("free_bets")]
    listed = [Decimal(str(value)) for value in limits["quickBets"]]
    default = Decimal(str(limits["defaultBet"]))
    return Summary(
        currency=game["currency"], free_bets=len(free), free_won=sum((Decimal(str(d["win"])) for d in free), Decimal(0)),
        paid_spins=len(rounds) - len(free),
        wrong=[f.id for f in analyse(Path(frames_path))[0] if f.verdict is Verdict.MISMATCH],
        default_bet=default, min_bet=Decimal(str(limits["minBet"])), lowest_listed=min(listed), default_listed=default in listed,
    )


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: launch_check.py <folder of runs>", file=sys.stderr)
        return 2
    runs = sorted(Path(argv[0]).glob("*/frames.jsonl"))
    if not runs:
        print(f"no run with frames.jsonl in {argv[0]}", file=sys.stderr)
        return 2
    print("| run | currency | free bets | won | paid spins | min bet | lowest in list | default bet | default in list | wrong rows |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    wrong = 0
    for frames in runs:
        found = summary(frames)
        wrong += len(found.wrong)
        print(f"| {frames.parent.name} | {found.currency} | {found.free_bets} | {found.free_won} | {found.paid_spins} | {found.min_bet} "
              f"| {found.lowest_listed} | {found.default_bet} | {'yes' if found.default_listed else 'NO'} | {', '.join(found.wrong) or 'none'} |")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
