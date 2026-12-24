// JS twin of TOOLS/common/redact.py: the same rule, the same vectors (common/redact_vectors.json).
import { createHash } from 'node:crypto';
const KEY = '(?:[a-z0-9_-]*(?:session(?:[_-]?(?:id|key))?|token|secret|api[_-]?key|signature)|authorization|(?:set-)?cookie|serverseed|uuid|jwt|password|passwd|private_?key|auth)';
// Plain form "key":"value": the value may hold escapes (\\u0041, \\/, \\") and is replaced whole.
const JSON_PLAIN = new RegExp(String.raw`("${KEY}"\s*:\s*")((?:[^"\\]|\\.)+)(")`, 'gi');
// Escaped form (JSON inside a JSON string) \"key\":\"value\": the value ends at the first \".
const JSON_ESCAPED = new RegExp(String.raw`(\\"${KEY}\\"\s*:\s*\\")((?:[^"\\]|\\(?!"))+)(\\")`, 'gi');
// `session=` and `token=` in a URL query and their percent-encoded forms (a session inside a return_url parameter).
// Any of the key names after ? or & (or their percent forms) is such a value too.
const QUERY_VALUE = new RegExp(String.raw`((?:session(?:[_-]?id)?|token)(?:=|%(?:25)*3D)|(?:[?&]|%(?:25)*(?:3F|26))${KEY}(?:=|%(?:25)*3D))([^&\s"'\\]+)`, 'gi');

const REVEALED_SEED = /((\\?)"serverSeed\\?"\s*:\s*\\?")([^"\\]+)(\\?")/g;

/** Put the SHA-256 of a revealed server seed beside it, so the reveal can be checked after the seed is redacted. */
export function addSeedDigest(text) {
  return text.replace(REVEALED_SEED, (whole, head, slash, value, tail) => {
    if (value === 'R') return whole;
    const sha = createHash('sha256').update(value).digest('hex');
    return `${head}${value}${tail},${slash}"serverSeedSha256${slash}":${slash}"${sha}${slash}"`;
  });
}

export function redact(text) {
  return text
    .replace(JSON_ESCAPED, (_m, head, _value, tail) => `${head}R${tail}`)
    .replace(JSON_PLAIN, (_m, head, _value, tail) => `${head}R${tail}`)
    .replace(QUERY_VALUE, (_m, head) => `${head}R`);
}

/** A binary frame is written as base64, where the text rules see nothing: its bytes are redacted first (one byte, one char). */
export function redactBytes(buffer) {
  return Buffer.from(redact(buffer.toString('latin1')), 'latin1');
}
