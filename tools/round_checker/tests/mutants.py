"""Seeded mutants of the one real Milk Runners round (fixture seq 35-38)."""

import copy
import dataclasses
from collections.abc import Callable
from decimal import Decimal

from common.config import FIXTURE_PATH, GameConfig, parse_initial_state
from common.frames import read_frames
from conftest import load_initial_state_data
from frame_decoder.decoder import Exchange, decode_all, pair_acks


def real_round() -> tuple[Exchange, Exchange, GameConfig, Decimal]:
    """(spin exchange, round_finished exchange, config, balance before the spin) of the real fixture."""
    exchanges = pair_acks(decode_all(read_frames(FIXTURE_PATH)))
    spin = next(e for e in exchanges if e.request.event == "spin")
    finished = next(e for e in exchanges if e.request.event == "round_finished")
    data = load_initial_state_data()
    return spin, finished, parse_initial_state(data), Decimal(str(data["player"]["balance"]))


def _with(exchange: Exchange, side: str, mutate: Callable[[dict], None]) -> Exchange:
    """Copy of an exchange with `mutate` applied to the request payload dict or the ACK `data` dict."""
    if side == "request":
        item = exchange.request
        new_data = copy.deepcopy(item.data)
        mutate(new_data[1])
        return Exchange(dataclasses.replace(item, data=new_data), exchange.ack)
    item = exchange.ack
    new_data = copy.deepcopy(item.data)
    mutate(new_data[0]["data"])
    return Exchange(exchange.request, dataclasses.replace(item, data=new_data))


def mutate_ack(exchange: Exchange, mutate: Callable[[dict], None]) -> Exchange:
    return _with(exchange, "ack", mutate)


def mutate_request(exchange: Exchange, mutate: Callable[[dict], None]) -> Exchange:
    return _with(exchange, "request", mutate)


def without_ack(exchange: Exchange) -> Exchange:
    return Exchange(exchange.request, None)


def with_numbers(
    spin: Exchange,
    *,
    bet: float | None = None,
    stake: float | None = None,
    win: float | None = None,
    multiplier: float | None = None,
    balance: float | None = None,
    max_win_reached: bool | None = None,
    mode: str | None = None,
) -> Exchange:
    """Set the money fields of a spin (request and ACK stay in step for bet and mode)."""

    def ack(data: dict) -> None:
        for key, value in (("bet", bet), ("stake", stake), ("win", win), ("mode", mode), ("maxWinReached", max_win_reached)):
            if value is not None:
                data[key] = value
        if multiplier is not None:
            data["round"]["multiplier"] = multiplier
        if balance is not None:
            data["player"]["balance"] = balance

    def request(data: dict) -> None:
        if bet is not None:
            data["bet"] = bet
        if mode is not None:
            data["mode"] = mode

    return mutate_ack(mutate_request(spin, request), ack)
