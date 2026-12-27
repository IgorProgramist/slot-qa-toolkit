import test from 'node:test';
import assert from 'node:assert/strict';
import { frameLine } from '../lib/frameline.mjs';

const base = { seq: 0, ts: null, dir: 'in', url: 'wss://h/socket.io/?EIO=4', payload: '0{}' };

test('seq comes first and the line is valid JSON in contract order', () => {
  const line = frameLine(base);
  assert.ok(line.startsWith('{"seq":0,'));
  assert.deepEqual(Object.keys(JSON.parse(line)), ['seq', 'ts', 'dir', 'url', 'payload']);
  assert.ok(!line.includes('\n'));
});

test('binary payload is base64 with binary true', () => {
  const parsed = JSON.parse(frameLine({ ...base, payload: Buffer.from([1, 2, 3, 4]) }));
  assert.equal(parsed.payload, 'AQIDBA==');
  assert.equal(parsed.binary, true);
});

test('optional fields appear only when set', () => {
  const parsed = JSON.parse(frameLine({ ...base, ts: '2026-12-21T14:18:00.123Z', note: 'redacted' }));
  assert.equal(parsed.ts, '2026-12-21T14:18:00.123Z');
  assert.equal(parsed.note, 'redacted');
  assert.ok(!('binary' in parsed) && !('altered' in parsed));
});

test('altered requires a non-empty note', () => {
  assert.throws(() => frameLine({ ...base, altered: true }), /note/);
  assert.throws(() => frameLine({ ...base, altered: true, note: '' }), /note/);
  const parsed = JSON.parse(frameLine({ ...base, altered: true, note: 'tamper: bet 0.5 -> 99' }));
  assert.equal(parsed.altered, true);
});

test('unicode line separators stay inside the JSON string', () => {
  const line = frameLine({ ...base, payload: '42["x\u2028y"]' });
  assert.equal(JSON.parse(line).payload, '42["x\u2028y"]');
});

test('rejects an unknown dir and a negative seq', () => {
  assert.throws(() => frameLine({ ...base, dir: 'sideways' }), /dir/);
  assert.throws(() => frameLine({ ...base, seq: -1 }), /seq/);
});
