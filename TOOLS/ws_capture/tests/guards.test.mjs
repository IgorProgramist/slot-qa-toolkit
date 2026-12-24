// Guards of the capture tools that need no browser: a test must not open the live demo, a stop ends the presses.
import test from 'node:test';
import assert from 'node:assert/strict';
import { liveUnderTest } from '../capture.mjs';
import { press } from '../window_matrix.mjs';
import { redact } from '../lib/redact.mjs';

test('a test run is not allowed to open the live demo or its game host', () => {
  for (const url of ['https://atata.games/games/x/play', 'https://api.spingogames.com/a']) { // guard-allow: addresses only
    assert.equal(liveUnderTest(url, { TEST_WORKER_INDEX: '0' }), true, url);
    assert.equal(liveUnderTest(url, {}), false, url);
  }
  assert.equal(liveUnderTest('http://127.0.0.1:5399/?from=atata.games', { NODE_TEST_CONTEXT: 'child' }), false); // guard-allow
});

test('after a stop nothing more is pressed', async () => {
  let clicks = 0;
  const locator = { click: async () => { clicks += 1; } };

  assert.equal(await press(locator, 10, () => 'HTTP 429'), false);
  assert.equal(clicks, 0);
});

test('a key in a web address is redacted like a key in the data, a language is not', () => {
  assert.equal(redact('https://h/p?api_key=abc123&password=p4ss&auth=zz&lang=en'), 'https://h/p?api_key=R&password=R&auth=R&lang=en');
  assert.equal(redact('{"sessionKey":"abc123","signature":"ffee"}'), '{"sessionKey":"R","signature":"R"}');
});
