"""One redaction function for capture, bug_report and evidence_index (the JS twin uses the same vectors).

Values of token-like JSON keys and `session=` in URL queries become `R`. A key is matched
case-insensitively: any key ending in `session`, `session_id`, `token`, `secret` or `api_key` (with `_`,
`-` or no separator), plus `authorization`, `cookie`, `set-cookie`, `serverSeed`, `uuid`, `jwt`, `password`, `passwd`,
`private_key` and `auth`.
`serverSeedHash`, `clientSeed` and `maxSessionSec` are deliberately not matched (public in provably
fair, or not a secret). A standalone SHA-256 of an artefact is never touched.
"""

import re

REPLACEMENT = "R"

_KEY = r"(?:[a-z0-9_-]*(?:session(?:[_-]?(?:id|key))?|token|secret|api[_-]?key|signature)|authorization|(?:set-)?cookie|serverseed|uuid|jwt|password|passwd|private_?key|auth)"
# Plain form "key":"value": the value may hold escapes (\\u0041, \\/, \\") and is replaced whole.
_JSON_PLAIN = re.compile(r'(?P<h>"' + _KEY + r'"\s*:\s*")(?P<v>(?:[^"\\]|\\.)+)(?P<t>")', re.IGNORECASE)
# Escaped form (JSON inside a JSON string) \"key\":\"value\": the value ends at the first \".
_JSON_ESCAPED = re.compile(r'(?P<h>\\"' + _KEY + r'\\"\s*:\s*\\")(?P<v>(?:[^"\\]|\\(?!"))+)(?P<t>\\")', re.IGNORECASE)
# `session=` and `token=` in a URL query and their percent-encoded forms (a session inside a return_url parameter).
# Any of the key names after ? or & (or their percent forms) is such a value too.
_QUERY_VALUE = re.compile(r"((?:session(?:[_-]?id)?|token)(?:=|%(?:25)*3D)|(?:[?&]|%(?:25)*(?:3F|26))" + _KEY + r"(?:=|%(?:25)*3D))"
                          r"([^&\s\"'\\]+)", re.IGNORECASE)


def redact(text: str) -> str:
    """Return `text` with secret values replaced by `R`; everything else is unchanged."""
    text = _JSON_ESCAPED.sub(lambda m: m["h"] + REPLACEMENT + m["t"], text)
    text = _JSON_PLAIN.sub(lambda m: m["h"] + REPLACEMENT + m["t"], text)
    return _QUERY_VALUE.sub(lambda m: m.group(1) + REPLACEMENT, text)
