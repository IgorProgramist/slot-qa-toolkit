import assert from 'node:assert/strict';
import test from 'node:test';
import { summary } from '../console_log.mjs';

const message = (type, text) => ({ type: () => type, text: () => text });

test('errors and warnings are counted once each, plain logs are left out', () => {
  const rows = summary([
    message('log', '[build] production'),
    message('warning', 'PixiJS Warning: textureSource'),
    message('error', 'Permissions policy violation'),
    message('warning', 'PixiJS Warning: textureSource'),
  ], ['uncaught: boom']);

  assert.deepEqual(rows, [
    { type: 'error', count: 1, text: 'uncaught: boom' },
    { type: 'error', count: 1, text: 'Permissions policy violation' },
    { type: 'warning', count: 2, text: 'PixiJS Warning: textureSource' },
  ]);
});

test('a session in an address is not written down', () => {
  const [row] = summary([message('error', 'GET https://x.test/game?session=not-a-real-session-value failed')]);

  assert.ok(!row.text.includes('not-a-real-session-value'), row.text);
});
