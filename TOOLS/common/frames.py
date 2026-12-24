"""Frame JSON-lines contract (02_REQUIREMENTS/specs/frame_jsonl_contract.md), read and validated."""

import json
from dataclasses import dataclass
from pathlib import Path

import jsonschema
from jsonschema.exceptions import best_match


class ContractError(ValueError):
    """The frames file breaks the contract; the message names the line."""


@dataclass(frozen=True)
class Frame:
    seq: int
    ts: str | None
    dir: str
    url: str
    payload: str
    binary: bool = False
    altered: bool = False
    note: str | None = None


FRAME_SCHEMA: dict[str, object] = {
    "type": "object",
    "required": ["seq", "dir", "url", "payload"],
    "additionalProperties": False,
    "properties": {
        "seq": {"type": "integer", "minimum": 0},
        "ts": {"type": ["string", "null"]},
        "dir": {"enum": ["out", "in"]},
        "url": {"type": "string"},
        "payload": {"type": "string"},
        "binary": {"type": "boolean"},
        "altered": {"type": "boolean"},
        "note": {"type": ["string", "null"]},
    },
}

_VALIDATOR = jsonschema.Draft202012Validator(FRAME_SCHEMA)


def _check_seq(seq: int, previous: int | None, where: str) -> None:
    if previous is None:
        if seq != 0:
            raise ContractError(f"{where}: first seq must be 0, got {seq}")
    elif seq == previous:
        raise ContractError(f"{where}: duplicate seq {seq}")
    elif seq < previous:
        raise ContractError(f"{where}: seq {seq} out of order after {previous}")
    elif seq != previous + 1:
        raise ContractError(f"{where}: gap in seq, {previous} then {seq}")


def read_frames(path: Path) -> list[Frame]:
    """Read a frames file; any contract breach raises ContractError instead of skipping a line."""
    text = Path(path).read_text(encoding="utf-8-sig")  # a BOM is not part of line 1
    lines = text.split("\n")  # not splitlines(): U+2028 may sit inside a payload
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        raise ContractError(f"{Path(path).name}: empty frames file")
    frames: list[Frame] = []
    for number, raw in enumerate(lines, start=1):
        where = f"{Path(path).name} line {number}"
        try:
            obj = json.loads(raw.removesuffix("\r"))
        except json.JSONDecodeError as error:
            raise ContractError(f"{where}: not JSON ({error.msg})") from error
        problem = best_match(_VALIDATOR.iter_errors(obj))
        if problem is not None:
            field = ".".join(str(p) for p in problem.absolute_path) or "(line)"
            raise ContractError(f"{where}: {field}: {problem.message}")
        frame = Frame(**{"ts": None, **obj})  # `ts` may be absent: contract says string or null
        if frame.altered and not frame.note:
            raise ContractError(f"{where}: altered frame without a note")
        _check_seq(frame.seq, frames[-1].seq if frames else None, where)
        frames.append(frame)
    return frames
