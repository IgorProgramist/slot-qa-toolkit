import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { addSeedDigest, redact, redactBytes } from '../lib/redact.mjs';

const HEX64 = '0123456789abcdef'.repeat(4);

test('the bytes of a binary frame lose the session and nothing else', () => {
  const around = (text) => Buffer.concat([Buffer.from([0xff, 0x00]), Buffer.from(text), Buffer.from([0x80, 0xc3])]);

  assert.deepEqual(redactBytes(around(`{"session":"${HEX64}"}`)), around('{"session":"R"}'));
});
const vectors = JSON.parse(readFileSync(new URL('../../common/redact_vectors.json', import.meta.url), 'utf8'));
const FAKE_ULID = '0000000000FAKE0000FAKE0000';
const fill = (text) => text.replaceAll('{HEX64}', HEX64).replaceAll('{HEX40}', HEX64.slice(0, 40)).replaceAll('{ULID}', FAKE_ULID);

test('the shared vector file has the named cases', () => {
  const names = vectors.map((v) => v.name);
  for (const name of ['session_key_64_hex', 'session_in_url_query', 'json_escaped_value', 'keeps_maxSessionSec']) {
    assert.ok(names.includes(name), name);
  }
});

for (const vector of vectors) {
  test(`same vectors as Python: ${vector.name}`, () => {
    assert.equal(redact(fill(vector.input)), fill(vector.expected));
  });
}

test('redact leaves the real fixture as it is: the guest nickname is not a secret (D-027, same rule as Python)', () => {
  const fixture = new URL('../../../tools/testdata/testing/real_samples/frames_milk_runners_2026-12-21.jsonl', import.meta.url);
  const lines = readFileSync(fixture, 'utf8').split('\n').filter(Boolean);
  assert.equal(lines.length, 53);
  assert.ok(lines.some((line) => line.includes('User344094')));
  for (const line of lines) assert.equal(redact(line), line);
});

test('a revealed seed leaves its digest behind, and the seed itself does not reach the file', () => {
  const sha = createHash('sha256').update('s33d').digest('hex');
  for (const frame of ['43/slot,9[{"serverSeed":"s33d","serverSeedHash":"h"}]', '{"payload":"[{\\"serverSeed\\":\\"s33d\\"}]"}']) {
    const written = redact(addSeedDigest(frame));
    assert.ok(written.includes(sha), written);
    assert.ok(!written.includes('s33d'), written);
  }
  assert.equal(addSeedDigest('{"serverSeedHash":"h"}'), '{"serverSeedHash":"h"}');
  assert.equal(addSeedDigest('{"serverSeed":"R"}'), '{"serverSeed":"R"}');
});
