"""Shared test helpers for every tool under TOOLS/ (plain json, no dependency on the decoder)."""

import json


def load_initial_state_data() -> dict:
    """Return `data` of the `initial_state` ACK of the real Milk Runners fixture.

    The ACK is the frame whose payload starts `43/slot,0[` (seq 4); the prefix is
    stripped and the rest is a JSON list whose first item is the ACK object.
    """
    from common.config import FIXTURE_PATH

    prefix = "43/slot,0"
    with FIXTURE_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            payload = json.loads(line)["payload"]
            if payload.startswith(prefix + "["):
                return json.loads(payload[len(prefix):])[0]["data"]
    raise AssertionError("no initial_state ACK (43/slot,0[) in the fixture")
