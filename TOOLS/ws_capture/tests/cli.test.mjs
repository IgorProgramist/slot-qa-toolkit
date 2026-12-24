// The command line refuses a number that would mean something else.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const capture = fileURLToPath(new URL('../capture.mjs', import.meta.url));

test('a fraction of a spin is refused before any browser starts', () => {
  const run = spawnSync(process.execPath, [capture, '--page-url', 'http://127.0.0.1:9', '--out', 'unused', '--spins', '1.5'], { encoding: 'utf8' });
  assert.equal(run.status, 2);
  assert.match(run.stdout + run.stderr, /whole number/);
});

test('--device without a name is refused, not measured as the desktop', async () => {
  const { spawnSync } = await import('node:child_process');
  const { fileURLToPath } = await import('node:url');
  const cli = fileURLToPath(new URL('../window_matrix.mjs', import.meta.url));
  for (const bad of [['--device'], ['--device=iPhone 13'], ['--device', '--out']]) {
    const run = spawnSync(process.execPath, [cli, '--page-url', 'http://127.0.0.1:9/', '--out', 'x', ...bad], { encoding: 'utf8', timeout: 20000 });
    assert.equal(run.status, 2, bad.join(' '));
    assert.match(run.stderr, /--device needs a name/);
  }
});

test('a picture the browser refuses in the window matrix is said and does not stop the run', async () => {
  const { picture } = await import('../window_matrix.mjs');
  const said = [];
  const page = { screenshot: async () => { throw new Error('Protocol error: Unable to capture screenshot\nat page'); } };
  assert.equal(await picture(page, 'out/iphone.png', (line) => said.push(line)), false);
  assert.deepEqual(said, ['screenshot not taken: iphone.png: Protocol error: Unable to capture screenshot']);
});

test('--manual-spins is a known flag', () => {
  const run = spawnSync(process.execPath, [capture, '--page-url', 'http://127.0.0.1:9', '--out', 'unused', '--manual-spins', '--spins', '1.5'], { encoding: 'utf8' });
  assert.match(run.stdout + run.stderr, /whole number/);
});

test('--double is a known flag', () => {
  const run = spawnSync(process.execPath, [capture, '--page-url', 'http://127.0.0.1:9', '--out', 'unused', '--double', 'Spin', '--spins', '1.5'], { encoding: 'utf8' });
  assert.match(run.stdout + run.stderr, /whole number/);
});
