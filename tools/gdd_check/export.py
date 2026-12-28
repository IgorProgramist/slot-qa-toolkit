"""The expected numbers of a slot, taken from recordings: our GDD. On the job the file comes from the company.

    py -3.14 -I -X utf8 tools/gdd_check/export.py [<folder of recordings>...]

Writes tools/testdata/testing/gdd_expected/<slot>.json, one block per currency, from the newest recording of each. It catches a
later change; it cannot prove the first numbers.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.frames import ContractError, read_frames  # noqa: E402
from frame_decoder.decoder import DecodeError, decode_all, pair_acks  # noqa: E402

BASE = Path(__file__).resolve().parents[2]
EXPECTED_DIR = BASE / "tools/testdata/testing" / "gdd_expected"
RECORDINGS = (BASE / "tools/testdata/testing", BASE / "tools/testdata/deployment" / "report" / "evidence")


def initial_states(frames: Path) -> list[dict]:
    """`data` of every initial_state ACK of a recording: one restarted in another currency holds two."""
    try:
        exchanges = pair_acks(decode_all(read_frames(Path(frames))))
    except (OSError, ContractError, DecodeError):
        return []
    found = []
    for exchange in exchanges:
        if exchange.request.event != "initial_state" or exchange.ack is None:
            continue
        body = exchange.ack.data
        if isinstance(body, list) and body and isinstance(body[0], dict):
            data = body[0].get("data")
            if isinstance(data, dict) and isinstance(data.get("game"), dict) and "math" in data["game"]:
                found.append(data)
    return found


def recorded(roots: list[Path]) -> list[tuple[str, Path, dict]]:
    """(recorded at, file, data) of every initial_state under the folders, oldest first."""
    found = []
    for frames in sorted({path for root in roots for path in Path(root).rglob("frames.jsonl")}):
        states = initial_states(frames)
        if states:
            with frames.open(encoding="utf-8") as handle:
                at = json.loads(handle.readline()).get("ts", "")
            found += [(at, frames, data) for data in states]
    return sorted(found, key=lambda row: (row[0], str(row[1])))


def expected(data: dict) -> dict:
    """The fields a GDD would give, for one currency."""
    game = data["game"]
    settings = game["settings"]
    limits = game["betLimits"]
    return {
        "build": game["math"].get("build"),
        "currency": game.get("currency"),
        "rtp": game["math"].get("rtp"),
        "volatility": game["math"].get("volatility"),
        "maxMultiplier": settings.get("maxMultiplier"),
        "grid": settings.get("grid"),
        "ways": settings.get("ways"),
        "paylines": settings.get("paylines"),
        "symbols": {s["id"]: sorted(s.get("roles") or []) for s in settings.get("symbols") or []},
        "paytable": settings.get("paytable"),
        "modes": {m["name"]: {"cost": m["cost"], "maxBet": m["maxBet"]} for m in game["modes"]},
        "betLimits": {key: limits.get(key) for key in ("minBet", "maxBet", "step", "precision", "defaultBet", "quickBets", "maxWin")},
        "bonusGames": settings.get("bonusGames"),
        "antes": settings.get("antes") or [],
        "gambleMaxAttempts": game.get("gambleMaxAttempts"),
    }


def main(argv: list[str]) -> int:
    newest: dict[str, dict[str, dict]] = {}
    for at, _, data in recorded([Path(p) for p in argv] or list(RECORDINGS)):
        block = expected(data) | {"recorded": at[:10]}
        newest.setdefault(data["game"]["game"], {})[block["currency"]] = block
    if not newest:
        print("no recording holds an initial_state", file=sys.stderr)
        return 2
    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    for slot, blocks in newest.items():
        (EXPECTED_DIR / f"{slot}.json").write_text(json.dumps(blocks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(slot, " ".join(sorted(blocks)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
