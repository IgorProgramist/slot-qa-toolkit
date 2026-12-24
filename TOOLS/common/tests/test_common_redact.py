import json
import re
from pathlib import Path

import pytest

from common.evidence_scan import SESSION_VALUE

from common.config import FIXTURE_PATH
from common.redact import redact

HEX64 = "0123456789abcdef" * 4
FAKE_ULID = "0000000000FAKE0000FAKE0000"
VECTORS_PATH = Path(__file__).resolve().parents[1] / "redact_vectors.json"
VECTORS = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
WORKLOG_ROOT = Path(__file__).resolve().parents[3]


def _fill(text: str) -> str:
    """Vectors never hold a literal 64-hex value (the repo guard would flag it): fill the placeholder."""
    return text.replace("{HEX64}", HEX64).replace("{HEX40}", HEX64[:40]).replace("{ULID}", FAKE_ULID)


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_redact_vectors(vector: dict[str, str]) -> None:
    assert redact(_fill(vector["input"])) == _fill(vector["expected"])


def test_vectors_cover_the_named_cases() -> None:
    names = {v["name"] for v in VECTORS}
    assert {"session_key_64_hex", "session_in_url_query", "json_escaped_value"} <= names
    assert {"keeps_sha256_of_an_artefact_field", "keeps_maxSessionSec", "keeps_short_hex"} <= names


def test_redact_replaces_64_hex_and_session_key() -> None:
    assert redact('{"session":"' + HEX64 + '"}') == '{"session":"R"}'


def test_redact_session_in_url_query_and_url_field() -> None:
    line = json.dumps({"url": "wss://h/s?EIO=4&session=" + HEX64, "seq": 3})
    out = redact(line)
    assert HEX64 not in out
    assert json.loads(out)["url"] == "wss://h/s?EIO=4&session=R"


def test_redact_json_escaped_value() -> None:
    line = json.dumps({"payload": '40/slot,{"session":"' + HEX64 + '"}'})
    out = redact(line)
    assert HEX64 not in out
    assert json.loads(out)["payload"] == '40/slot,{"session":"R"}'


def test_redact_keeps_sha256_of_an_artefact() -> None:
    for text in (HEX64 + "  report.html", json.dumps({"sha256": HEX64})):
        assert redact(text) == text


def test_redact_keeps_maxSessionSec_and_clientSeed() -> None:
    text = '{"maxSessionSec":"900","clientSeed":"62OUyVeUGCRnTpU6","serverSeedHash":"' + HEX64 + '"}'
    assert redact(text) == text


def test_redact_leaves_short_hex_alone() -> None:
    text = '{"sid":"abc123","t":"deadbeef"}'
    assert redact(text) == text


def test_redact_leaves_the_fixture_as_it_is() -> None:
    """D-027: the guest nickname in the fixture is not a secret and stays; nothing else there needs redacting."""
    lines = FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
    assert any("User344094" in line for line in lines)
    for line in lines:
        assert redact(line) == line


_SECRET = re.compile(r"session[\\\"=: ]+[0-9a-fA-F]{40,}|" + SESSION_VALUE.pattern + r"|uuid[\\\"=: ]+[0-9a-f]{40}", re.IGNORECASE)
_BINARY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".mp4", ".webm", ".zip", ".xlsx", ".woff", ".woff2", ".ttf"}
_SKIP_DIRS = {"_testbed", "node_modules", "__pycache__", ".git", ".pytest_cache"}


def test_no_secret_in_repo_files() -> None:
    """A 40+ hex string right after `session` (key, query or escaped) must not sit in any worklog text file."""
    hits: list[str] = []
    for path in WORKLOG_ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() in _BINARY_SUFFIXES:
            continue
        if _SKIP_DIRS & set(path.relative_to(WORKLOG_ROOT).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if _SECRET.search(text):
            hits.append(str(path.relative_to(WORKLOG_ROOT)))
    assert hits == []


def test_secret_guard_flags_a_planted_guest_uuid() -> None:
    assert _SECRET.search('{"uuid":"' + HEX64[:40] + '"}')


def test_secret_guard_flags_a_planted_session_value() -> None:
    assert _SECRET.search('wss://h/s?session=' + HEX64)
    assert _SECRET.search('{\\"session\\":\\"' + HEX64 + '\\"}')
    assert not _SECRET.search(HEX64 + "  report.html")


def test_secret_guard_flags_the_percent_encoded_ulid_form_that_leaked_once() -> None:
    assert _SECRET.search("return_url=x%3Flobby_session%3D" + "01JZ8Q4S9T7V2W3X4Y5Z6A7B8C")
    assert not _SECRET.search("lobby_session%3D<ULID> was the leaked form")
