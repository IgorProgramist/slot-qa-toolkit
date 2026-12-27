"""One command from a frames file to a report: frames -> decode -> pair ACKs -> config -> round checks -> report.

    py -3.14 -I "tools/run_slice.py" <frames.jsonl> <slot> <out_dir>

Under `-I` the script folder is NOT on sys.path, so this file inserts its own parent before its imports.
"""

import dataclasses
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import parse_initial_state  # noqa: E402
from common.frames import read_frames  # noqa: E402
from common.verdicts import Finding, Verdict  # noqa: E402
from config_check.facts import check_observed_wins, check_second_sources  # noqa: E402
from config_check.missed import compare_wins, unjudged_boards  # noqa: E402
from fair_check.fair import check_fairness  # noqa: E402
from frame_decoder.decoder import Exchange, decode_all, pair_acks, repeated_acks  # noqa: E402
from report_build.minimal import build_report  # noqa: E402
from round_checker.checker import balance_after_round, check_round, free_bet_payout  # noqa: E402


def _ack_data(exchange: Exchange) -> dict | None:
    if exchange.ack is None or not isinstance(exchange.ack.data, list) or not exchange.ack.data:
        return None
    data = exchange.ack.data[0].get("data") if isinstance(exchange.ack.data[0], dict) else None
    return data if isinstance(data, dict) else None


def _money(value: object) -> Decimal | None:
    return None if value is None or isinstance(value, bool) else Decimal(str(value))


def _balance_after_spin_and_win(spin: Exchange) -> Decimal | None:
    """The next round starts from: the spin ACK balance (after the stake) plus the win credited at round_finished."""
    data = _ack_data(spin)
    if data is None:
        return None
    balance = _money(data.get("player", {}).get("balance"))
    win = free_bet_payout(data) if isinstance(data.get("free_bets"), dict) else _money(data.get("win"))
    return None if balance is None or win is None else balance + win


def _sessions(exchanges: list[Exchange]) -> list[list[Exchange]]:
    """A capture can hold more than one guest (Launch settings restarts the game): each has its own balance chain.
    A reconnect of the same guest does not split, so a win lost on the way is still seen."""
    found: list[list[Exchange]] = [[]]
    player = None
    for exchange in exchanges:
        data = _ack_data(exchange) if exchange.request.event == "initial_state" else None
        if data is not None:
            name = data.get("player", {}).get("nickname")
            if player is not None and name != player:
                found.append([])
            player = name
        found[-1].append(exchange)
    return found


def analyse(frames_path: Path) -> tuple[list[Finding], bool | None, int]:
    """Findings of every spin round in the file, the game's `funMode` flag and the number of rounds."""
    decoded = decode_all(read_frames(frames_path))
    findings: list[Finding] = []
    fun_mode, rounds, seen = None, 0, 0
    sessions = _sessions(pair_acks(decoded))
    total = sum(e.request.event == "spin" for session in sessions for e in session)
    for number, session in enumerate(sessions):
        spins = sum(e.request.event == "spin" for e in session)
        if not spins and number + 1 < len(sessions):
            continue  # restarted before a bet: nothing to judge
        found, fun_mode, counted = _analyse_session(session, seen, total)
        findings.extend(found)
        rounds, seen = rounds + counted, seen + spins
    for extra in repeated_acks(decoded):
        findings.append(Finding(f"DUPLICATE ACK seq {extra.seq}", Verdict.MISMATCH, "one answer for one request",
                                "a second answer", "frames", "the same request was answered again"))
    return findings, fun_mode, rounds


def _analyse_session(exchanges: list[Exchange], seen: int, total: int) -> tuple[list[Finding], bool | None, int]:
    initial = next((e for e in exchanges if e.request.event == "initial_state" and e.ack is not None), None)
    initial_data = _ack_data(initial) if initial is not None else None
    if initial_data is None:
        raise ValueError("no initial_state ACK in the frames: the config is the machine spec of every check")
    config = parse_initial_state(initial_data)
    spins = [e for e in exchanges if e.request.event == "spin"]
    finished_by_ulid = {
        e.request.data[1].get("ulid"): e
        for e in exchanges
        if e.request.event == "round_finished" and len(e.request.data) > 1 and isinstance(e.request.data[1], dict)
    }
    before = _money(initial_data.get("player", {}).get("balance"))
    free_before = _money(initial_data.get("player", {}).get("freeBetsBalance"))
    # The grant is listed in initial_state or, when the player takes it later, in the free_bets_start answer.
    granted = initial_data.get("player", {}).get("free_bets") or [
        _ack_data(e) or {} for e in exchanges if e.request.event == "free_bets_start"] or [{}]
    free_left = _money(granted[0].get("remainingBets"))
    findings: list[Finding] = []
    refused = 0
    for index, spin in enumerate(spins):
        if not (_ack_data(spin) or {}).get("round"):
            refused += 1
            findings.append(
                Finding(f"REFUSED #{seen + index + 1}", Verdict.NOT_OBSERVED, "a round in the spin answer", None, "frames",
                        "the spin was refused or not answered: it is not counted as a checked round")
            )
        ulid = spin.request.data[1].get("ulid") if len(spin.request.data) > 1 else None
        following = spins[index + 1] if index + 1 < len(spins) else None
        if index and before is None:
            # Said as its own row, so "not checked because a round is missing" is not read as "the balance is wrong".
            findings.append(
                Finding(
                    id=f"CHAIN #{seen + index + 1}",
                    verdict=Verdict.NOT_OBSERVED,
                    expected=f"round_finished ACK of round {index}",
                    actual=None,
                    source="frames",
                    note="balance chain broken: the balance before this round is unknown",
                )
            )
        round_findings = check_round(spin, finished_by_ulid.get(ulid), config, before, balance_after_round(following), free_before, free_left)
        answer = _ack_data(spin) or {}
        free_before = _money(answer.get("player", {}).get("freeBetsBalance"))
        free_left = _money((answer.get("free_bets") or {}).get("remainingBets"))
        if total > 1:
            round_findings = [dataclasses.replace(f, id=f"{f.id} #{seen + index + 1}") for f in round_findings]
        findings.extend(round_findings)
        finished = finished_by_ulid.get(ulid)
        # The win is credited at round_finished: without it (or its ACK) the next balance before is unknown, not guessed.
        before = _balance_after_spin_and_win(spin) if finished is not None and finished.ack is not None else None
    findings.extend(check_observed_wins(spins, config))
    findings.extend(check_second_sources(initial_data, spins))
    findings.extend(check_fairness(exchanges))
    for d in compare_wins(spins, config):  # a win read from the board that was not declared, or the reverse
        findings.append(
            Finding(f"{d.kind.upper()} {d.symbol}x{d.length} seq {d.seq} step {d.step}", Verdict.MISMATCH,
                    "the wins the board shows", d.kind, f"spin ACK seq {d.seq}", "a lead to check on the board")
        )
    for seq, step in unjudged_boards(spins, config):
        findings.append(Finding(f"BOARD seq {seq} step {step}", Verdict.NOT_OBSERVED, "a board that fits the grid", None,
                                "frames", "wins not read from this board"))
    return findings, initial_data["game"].get("funMode"), len(spins) - refused


def run_slice(frames_path: Path, slot: str, out_dir: Path, partial: str | None = None, analysed: tuple | None = None) -> Path:
    """Write `<out_dir>/report.html` for one captured session and return its path."""
    frames_path = Path(frames_path)
    findings, fun_mode, rounds = analysed or analyse(frames_path)
    others = sorted(p for p in frames_path.parent.iterdir() if p.is_file() and p.name not in {frames_path.name, "report.html"})
    shots = sorted((frames_path.parent / "screenshots").glob("*.png"))
    errors = frames_path.parent / "http_errors.txt"
    refused = errors.read_text(encoding="utf-8").splitlines() if errors.is_file() else []
    return build_report(slot, findings, [frames_path, *others, *shots], Path(out_dir) / "report.html", fun_mode=fun_mode, rounds=rounds,
                        partial=partial, refused=refused)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: run_slice.py <frames.jsonl> <slot> <out_dir>", file=sys.stderr)
        return 2
    try:
        analysed = analyse(Path(argv[0]))
        print(run_slice(Path(argv[0]), argv[1], Path(argv[2]), analysed=analysed))
        findings, _, rounds = analysed
        if rounds == 0:
            print("no spin was answered with a round: nothing was checked", file=sys.stderr)
            # a refused spin is a failure; a recording that never held a spin has nothing to check
            return 1 if any(f.id.startswith("REFUSED") for f in findings) else 2
    except Exception as error:  # a named error and exit code 1, never a half report
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
