import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from common.config import FIXTURE_PATH
from common.frames import Frame, read_frames
from frame_decoder.decoder import (
    DecodeError,
    Decoded,
    Exchange,
    decode_all,
    decode_frame,
    decode_socketio,
    pair_acks,
    server_pushes,
)

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "vectors.json").read_text(encoding="utf-8"))
URL = "wss://api.example/socket.io/?EIO=4&transport=websocket"


def _frame(seq: int, direction: str, payload: str, binary: bool = False) -> Frame:
    return Frame(seq=seq, ts=None, dir=direction, url=URL, payload=payload, binary=binary)


def _decode(frames: list[Frame]) -> list[Decoded]:
    return decode_all(frames)


@pytest.mark.parametrize("vector", VECTORS, ids=[v["raw"][:40] for v in VECTORS])
def test_vectors_decode_exactly(vector: dict) -> None:
    if vector["layer"] == "engine":
        got = decode_frame(_frame(7, "in", vector["raw"]))
        assert (got.seq, got.dir) == (7, "in")
    else:
        got = decode_socketio(vector["raw"])
    assert got.raw == vector["raw"]
    for field in ("engine", "socket_type", "namespace", "ack_id", "event", "data"):
        assert getattr(got, field) == vector[field], field


def test_vectors_file_has_14_vectors_in_both_layers() -> None:
    assert len(VECTORS) == 14
    assert {v["layer"] for v in VECTORS} == {"engine", "socket"}


# More examples from the Socket.IO protocol page (read through Context7 2026-12-21).
DOCS_EXTRA = [
    ("socket", '212["foo"]', "EVENT", "/", 12, "foo"),
    ("socket", '3/admin,13["bar"]', "ACK", "/admin", 13, None),
    ("socket", '51-/admin,13["test",{"_placeholder":true,"num":0}]', "BINARY_EVENT", "/admin", 13, "test"),
    ("socket", '61-15["bar",{"_placeholder":true,"num":0}]', "BINARY_ACK", "/", 15, None),
    ("socket", '52-/admin,["baz",{"_placeholder":true,"num":0},{"_placeholder":true,"num":1}]', "BINARY_EVENT", "/admin", None, "baz"),
    ("engine", '461-/admin,1[{"_placeholder":true,"num":0}]', "BINARY_ACK", "/admin", 1, None),
    ("socket", "0/admin", "CONNECT", "/admin", None, None),
    ("socket", '4"Not authorized"', "CONNECT_ERROR", "/", None, None),
]


@pytest.mark.parametrize("layer, raw, socket_type, namespace, ack_id, event", DOCS_EXTRA)
def test_documented_examples(layer: str, raw: str, socket_type: str, namespace: str, ack_id: int | None, event: str | None) -> None:
    got = decode_frame(_frame(0, "in", raw)) if layer == "engine" else decode_socketio(raw)
    assert (got.socket_type, got.namespace, got.ack_id, got.event) == (socket_type, namespace, ack_id, event)


@pytest.mark.parametrize("raw, engine", [("1", "close"), ("6", "noop")])
def test_engine_close_and_noop(raw: str, engine: str) -> None:
    got = decode_frame(_frame(0, "in", raw))
    assert got.engine == engine and got.socket_type is None and got.data is None


@pytest.mark.parametrize(
    "payload",
    [
        "",  # empty frame
        "9",  # unknown Engine.IO type
        "x",  # not a digit
        "4",  # a message with no Socket.IO packet
        "49[]",  # unknown Socket.IO type (the plan's RED case)
        "47[]",
        '42/slot,notjson',  # data is not JSON
        "0not-json",  # Engine.IO open must carry JSON
        "42{}",  # EVENT data must be a list
        "42[]",  # EVENT needs an event name
        "42[1]",  # event name must be a string
        '43/slot,1{}',  # ACK data must be a list
        '421-["a"]',  # attachments only on binary packets
        '45["a"]',  # a binary packet needs its attachment count
        "46[]",
        "1x",  # close takes no data
        "6x",
    ],
)
def test_unknown_or_malformed_raises_decodeerror(payload: str) -> None:
    with pytest.raises(DecodeError):
        decode_frame(_frame(3, "in", payload))


def test_decodeerror_names_the_seq_in_decode_all() -> None:
    with pytest.raises(DecodeError, match="seq 1"):
        decode_all([_frame(0, "in", "2"), _frame(1, "in", "49[]")])


def test_decode_socketio_alone_refuses_bad_input() -> None:
    for packet in ("", "7[]", "x"):
        with pytest.raises(DecodeError):
            decode_socketio(packet)


def test_binary_flag_frame_is_kept_as_binary() -> None:
    event = _frame(0, "in", '451-["baz",{"_placeholder":true,"num":0}]')
    attachment = _frame(1, "in", "AQIDBA==", binary=True)  # base64 of 01 02 03 04
    first, second = decode_all([event, attachment])
    assert first.socket_type == "BINARY_EVENT" and first.data[1] == {"_placeholder": True, "num": 0}
    assert second.engine == "binary" and second.event is None and second.socket_type is None
    assert second.raw == "AQIDBA=="
    assert pair_acks([first, second]) == [] and server_pushes([first, second]) == [first]


def test_event_name_and_ack_of_spin() -> None:
    got = decode_frame(_frame(35, "out", '42/slot,14["spin",{"bet":0.5,"mode":"base","ulid":"U"}]'))
    assert (got.event, got.ack_id, got.namespace, got.socket_type) == ("spin", 14, "/slot", "EVENT")
    ack = decode_frame(_frame(36, "in", '43/slot,14[{"event":"spin","status":true}]'))
    assert (ack.event, ack.ack_id, ack.socket_type) == ("spin", 14, "ACK")


def test_real_fixture_pairs_every_ack() -> None:
    decoded = decode_all(read_frames(FIXTURE_PATH))
    exchanges = pair_acks(decoded)
    requests = [d for d in decoded if d.dir == "out" and d.socket_type == "EVENT" and d.ack_id is not None]
    assert len(exchanges) == len(requests) > 20
    for exchange in exchanges:
        assert isinstance(exchange, Exchange)
        assert exchange.ack is not None, f"no ACK for seq {exchange.request.seq}"
        assert exchange.ack.dir == "in" and exchange.ack.ack_id == exchange.request.ack_id
        assert exchange.ack.event == exchange.request.event
    spin = next(e for e in exchanges if e.request.event == "spin")
    assert (spin.request.seq, spin.ack.seq, spin.request.ack_id) == (35, 36, 14)
    finished = next(e for e in exchanges if e.request.event == "round_finished")
    assert (finished.request.seq, finished.ack.seq) == (37, 38)


def test_real_fixture_has_no_server_pushes() -> None:
    """The client `ping` is an OUT event acked by a 43; the fixture holds no incoming 42 push."""
    assert server_pushes(decode_all(read_frames(FIXTURE_PATH))) == []


def test_seeded_incoming_event_without_ack_id_is_a_push() -> None:
    frames = [_frame(0, "in", '42/slot,["balance_update",{"balance":1}]'), _frame(1, "out", '42/slot,1["ping",{}]')]
    pushes = server_pushes(decode_all(frames))
    assert [p.event for p in pushes] == ["balance_update"]


def test_same_ack_id_in_two_namespaces_pairs_separately() -> None:
    frames = [
        _frame(0, "out", '42/a,1["x"]'),
        _frame(1, "out", '42/b,1["y"]'),
        _frame(2, "in", '43/b,1[{"event":"y"}]'),
        _frame(3, "in", '43/a,1[{"event":"x"}]'),
    ]
    first, second = pair_acks(decode_all(frames))
    assert (first.request.namespace, first.ack.seq) == ("/a", 3)
    assert (second.request.namespace, second.ack.seq) == ("/b", 2)


def test_ack_id_reuse_after_completion_pairs_in_order() -> None:
    frames = [
        _frame(0, "out", '42/slot,1["a"]'),
        _frame(1, "in", '43/slot,1[{"event":"a"}]'),
        _frame(2, "out", '42/slot,1["b"]'),
        _frame(3, "in", '43/slot,1[{"event":"b"}]'),
    ]
    first, second = pair_acks(decode_all(frames))
    assert (first.ack.seq, second.ack.seq) == (1, 3)


def test_unanswered_request_has_no_ack_and_unsolicited_ack_is_ignored() -> None:
    frames = [
        _frame(0, "in", '43/slot,9[{"event":"ghost"}]'),
        _frame(1, "out", '42/slot,5["spin",{}]'),
    ]
    exchanges = pair_acks(decode_all(frames))
    assert len(exchanges) == 1 and exchanges[0].ack is None and exchanges[0].request.seq == 1


def test_a_duplicate_pending_ack_id_keeps_both_requests() -> None:
    frames = [_frame(0, "out", '42/slot,1["a"]'), _frame(1, "out", '42/slot,1["b"]'), _frame(2, "in", '43/slot,1[{"event":"b"}]')]
    first, second = pair_acks(decode_all(frames))
    assert first.ack is None and second.ack.seq == 2


def _encode_socketio(ptype: int, namespace: str | None, ack: int | None, data: object) -> str:
    return f"{ptype}{namespace + ',' if namespace else ''}{'' if ack is None else ack}{json.dumps(data, separators=(',', ':'))}"


@settings(derandomize=True, deadline=None)
@given(
    namespace=st.one_of(st.none(), st.from_regex(r"/[a-z]{1,8}", fullmatch=True)),
    ack=st.one_of(st.none(), st.integers(min_value=0, max_value=10**6)),
    is_event=st.booleans(),
)
def test_roundtrip_namespace_and_ack(namespace: str | None, ack: int | None, is_event: bool) -> None:
    if is_event:
        packet = _encode_socketio(2, namespace, ack, ["ev", {"n": 1}])
    else:
        packet = _encode_socketio(3, namespace, ack, [{"event": "ev"}])
    got = decode_socketio(packet)
    assert got.namespace == (namespace or "/")
    assert got.ack_id == ack
    assert got.event == "ev"
    assert got.socket_type == ("EVENT" if is_event else "ACK")
