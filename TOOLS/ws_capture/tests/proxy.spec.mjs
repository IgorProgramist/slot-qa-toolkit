import { expect, test } from '@playwright/test';
import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { capture } from '../capture.mjs';

const FAST = { paceMs: 0, gateTimeoutS: 8 };

test('--proxy sends the game through the proxy, so Charles sees it', async ({}, testInfo) => {
  const asked = [];
  const proxy = createServer((request, response) => { asked.push(request.url); response.writeHead(502); response.end(); });
  await new Promise((resolve) => proxy.listen(0, '127.0.0.1', resolve));
  try {
    await capture({ url: 'http://game.invalid/play', outDir: testInfo.outputPath('p'), proxy: `http://127.0.0.1:${proxy.address().port}`, spins: 0, ...FAST }).catch(() => {});
  } finally {
    proxy.close();
  }
  expect(asked.some((url) => url.startsWith('http://game.invalid/play'))).toBe(true);
});

// Seen live: the flag was read and then dropped on the way to the run, and Charles saw nothing of the game.
test('the command line hands --proxy to the run', async ({}, testInfo) => {
  const asked = [];
  const proxy = createServer((request, response) => { asked.push(request.url); response.writeHead(502); response.end(); });
  await new Promise((resolve) => proxy.listen(0, '127.0.0.1', resolve));
  const tool = fileURLToPath(new URL('../capture.mjs', import.meta.url));
  const child = spawn('node', [tool, '--page-url', 'http://game.invalid/play', '--out', testInfo.outputPath('c'), '--proxy', `http://127.0.0.1:${proxy.address().port}`, '--spins', '0', '--gate-timeout-s', '8']);
  try {
    await new Promise((resolve) => child.on('exit', resolve));
  } finally {
    proxy.close();
  }
  expect(asked.some((url) => url.startsWith('http://game.invalid/play'))).toBe(true);
});

test('--proxy with a real phone is refused: the phone keeps its own network', async ({}, testInfo) => {
  await expect(capture({ url: 'http://game.invalid/', outDir: testInfo.outputPath('a'), android: true, proxy: 'http://127.0.0.1:1', ...FAST }))
    .rejects.toMatchObject({ code: 'BAD_ARG' });
});
