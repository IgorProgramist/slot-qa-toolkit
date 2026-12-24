"""Decode captured frames (Engine.IO v4 wrapping Socket.IO v4) and pair requests with ACKs.

Grammar (socket.io docs v4, socket-io-protocol): `<type>[<attachments>-][<namespace>,][<ack id>][<json>]`;
a Socket.IO packet travels inside an Engine.IO `message` (wire prefix `4`), so `42["foo"]` is
Engine.IO message + Socket.IO EVENT. A packet that cannot be decoded raises DecodeError: a frame
is never skipped silently.
"""

import dataclasses
import json
import re
from dataclasses import dataclass

from common.frames import Frame

ENGINE_TYPES = {"0": "open", "1": "close", "2": "ping", "3": "pong", "4": "message", "5": "upgrade", "6": "noop"}
SOCKET_TYPES = ("CONNECT", "DISCONNECT", "EVENT", "ACK", "CONNECT_ERROR", "BINARY_EVENT", "BINARY_ACK")
_EVENT_TYPES = ("EVENT", "BINARY_EVENT")
_ACK_TYPES = ("ACK", "BINARY_ACK")
_BINARY_TYPES = ("BINARY_EVENT", "BINARY_ACK")

_PACKET = re.compile(r"(?P<type>\d)(?:(?P<attachments>\d+)-)?(?:(?P<ns>/[^,]*)(?:,|$))?(?P<ack>\d+)?(?P<data>.*)", re.DOTALL)


class DecodeError(ValueError):
    """A frame is not valid Engine.IO / Socket.IO."""


@dataclass(frozen=True)
class Decoded:
    seq: int
    dir: str
    engine: str
    socket_type: str | None
    namespace: str | None
    ack_id: int | None
    event: str | None
    data: object | None
    raw: str


@dataclass(frozen=True)
class Exchange:
    request: Decoded
    ack: Decoded | None


def _json(text: str, what: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise DecodeError(f"{what}: data is not JSON ({error.msg})") from error


def decode_socketio(packet: str, seq: int = -1, dir: str = "") -> Decoded:
    """Decode a bare Socket.IO packet (no Engine.IO prefix)."""
    match = _PACKET.fullmatch(packet)
    if match is None:
        raise DecodeError(f"not a Socket.IO packet: {packet[:40]!r}")
    type_number = int(match["type"])
    if type_number >= len(SOCKET_TYPES):
        raise DecodeError(f"unknown Socket.IO packet type {type_number}")
    socket_type = SOCKET_TYPES[type_number]
    if socket_type in _BINARY_TYPES and match["attachments"] is None:
        raise DecodeError(f"{socket_type} without an attachment count")
    if socket_type not in _BINARY_TYPES and match["attachments"] is not None:
        raise DecodeError(f"{socket_type} cannot carry attachments")
    data = _json(match["data"], socket_type) if match["data"] else None
    event: str | None = None
    if socket_type in _EVENT_TYPES:
        if not (isinstance(data, list) and data and isinstance(data[0], str)):
            raise DecodeError(f"{socket_type} data must be a list that starts with the event name")
        event = data[0]
    elif socket_type in _ACK_TYPES:
        if not isinstance(data, list):
            raise DecodeError(f"{socket_type} data must be a list")
        first = data[0] if data else None
        if isinstance(first, dict) and isinstance(first.get("event"), str):
            event = first["event"]  # the game's ACK carries the event name inside its first item
    return Decoded(
        seq=seq,
        dir=dir,
        engine="message",
        socket_type=socket_type,
        namespace=match["ns"] or "/",
        ack_id=int(match["ack"]) if match["ack"] is not None else None,
        event=event,
        data=data,
        raw=packet,
    )


def decode_frame(frame: Frame) -> Decoded:
    """Decode one captured frame (Engine.IO packet, usually wrapping a Socket.IO packet)."""
    payload = frame.payload
    if frame.binary:  # a raw attachment that follows a BINARY_EVENT: kept, never paired
        return Decoded(frame.seq, frame.dir, "binary", None, None, None, None, None, payload)
    engine = ENGINE_TYPES.get(payload[:1])
    if engine is None:
        raise DecodeError(f"unknown Engine.IO packet type in {payload[:20]!r}")
    rest = payload[1:]
    if engine == "message":
        if not rest:
            raise DecodeError("Engine.IO message without a Socket.IO packet")
        return dataclasses.replace(decode_socketio(rest, frame.seq, frame.dir), raw=payload)
    data: object | None
    if engine == "open":
        data = _json(rest, "Engine.IO open")
    elif engine in ("ping", "pong"):
        data = rest or None  # "probe" during an upgrade
    elif rest:
        raise DecodeError(f"Engine.IO {engine} takes no data, got {rest[:20]!r}")
    else:
        data = None
    return Decoded(frame.seq, frame.dir, engine, None, None, None, None, data, payload)


def decode_all(frames: list[Frame]) -> list[Decoded]:
    decoded: list[Decoded] = []
    for frame in frames:
        try:
            decoded.append(decode_frame(frame))
        except DecodeError as error:
            raise DecodeError(f"seq {frame.seq}: {error}") from error
    return decoded


def server_pushes(decoded: list[Decoded]) -> list[Decoded]:
    """Incoming EVENT packets with no ack id (balance updates and the like)."""
    return [d for d in decoded if d.dir == "in" and d.socket_type in _EVENT_TYPES and d.ack_id is None]


def repeated_acks(decoded: list[Decoded]) -> list[Decoded]:
    """Second and later answers to one request, which `pair_acks` drops: a settlement said twice is worth a look."""
    open_keys: set[tuple] = set()
    answered: set[tuple] = set()
    repeated = []
    for item in decoded:
        if item.socket_type in _EVENT_TYPES and item.ack_id is not None:
            key = (item.dir, item.namespace, item.ack_id)
            open_keys.add(key)
            answered.discard(key)
        elif item.socket_type == "CONNECT":
            open_keys = {key for key in open_keys if key[1] != item.namespace}
            answered = {key for key in answered if key[1] != item.namespace}
        elif item.socket_type in _ACK_TYPES and item.ack_id is not None:
            key = ("out" if item.dir == "in" else "in", item.namespace, item.ack_id)
            if key in answered:
                repeated.append(item)
            elif key in open_keys:
                open_keys.discard(key)
                answered.add(key)
    return repeated


def pair_acks(decoded: list[Decoded]) -> list[Exchange]:
    """Pair each EVENT that asks for an ACK with the ACK of the same namespace and id.

    Ack ids are per namespace and may be reused once answered, so the key is (direction of the
    request, namespace, ack id) and an answered key is freed. An unanswered request keeps ack=None;
    an ACK nobody asked for is ignored.
    """
    requests: list[Decoded] = []
    answers: dict[int, Decoded] = {}
    pending: dict[tuple[str, str | None, int], int] = {}
    for item in decoded:
        if item.socket_type in _EVENT_TYPES and item.ack_id is not None:
            pending[(item.dir, item.namespace, item.ack_id)] = len(requests)
            requests.append(item)
        elif item.socket_type == "CONNECT":
            # A new connection counts its ids from the start: an answer on it is not for a request of the old one.
            pending = {key: index for key, index in pending.items() if key[1] != item.namespace}
        elif item.socket_type in _ACK_TYPES and item.ack_id is not None:
            opposite = "out" if item.dir == "in" else "in"
            index = pending.pop((opposite, item.namespace, item.ack_id), None)
            if index is not None:
                answers[index] = item
    return [Exchange(request, answers.get(index)) for index, request in enumerate(requests)]
