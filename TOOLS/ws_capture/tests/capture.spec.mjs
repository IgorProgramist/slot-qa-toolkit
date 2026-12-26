import { test, expect } from '@playwright/test';
import { chromium } from 'playwright';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import { fileURLToPath } from 'node:url';
import { capture, clickInPlace } from '../capture.mjs';

const BASE = 'http://127.0.0.1:5399/';
const CLI = fileURLToPath(new URL('../capture.mjs', import.meta.url));
const FAST = { paceMs: 0 }; // tests only; the live default is a human pace of 2 s between actions
const HEX64 = '0123456789abcdef'.repeat(4);

const readFrames = (framesPath) =>
  readFileSync(framesPath, 'utf8').split('\n').filter(Boolean).map((line) => JSON.parse(line));
const isAck = (frame, event) => frame.dir === 'in' && frame.payload.startsWith('43') && frame.payload.includes(`"event":"${event}"`);

test('registered before goto: captures N frames in order and the handshake first', async ({}, testInfo) => {
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, keepScreenshots: true, ...FAST });
  const frames = readFrames(result.framesPath);
  expect(frames.map((f) => f.seq)).toEqual(frames.map((_, i) => i));
  expect(frames[0].dir).toBe('in');
  expect(frames[0].payload.startsWith('0{')).toBe(true); // Engine.IO open (the handshake), seq 0
  expect(frames.some((f) => f.dir === 'out' && f.payload.includes('["spin",'))).toBe(true);
  expect(frames.some((f) => isAck(f, 'spin'))).toBe(true);
  expect(frames.some((f) => f.dir === 'out' && f.payload.includes('["round_finished",'))).toBe(true);
  expect(result.kicked).toBe(false);
  expect(result.screenshots.length).toBeGreaterThan(0);
});

test('presses the Play dialog first (its button loads, then Spin is enabled)', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?splash=1', outDir: testInfo.outputPath('run'), spins: 1, keepScreenshots: true, ...FAST });
  const frames = readFrames(result.framesPath);
  expect(frames.some((f) => isAck(f, 'spin'))).toBe(true);
  expect(result.pressed).toContain('Play');
});

test('passes an intro window with START and presses the real Spin button, not one that only mentions spin', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?intro=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  expect(result.pressed).toEqual(['intro: START']);
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
});

test('files of an earlier run in the output folder (diagnostics, http errors, aria) are removed at the start', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  mkdirSync(out, { recursive: true });
  for (const stale of ['diagnostics.txt', 'diagnostics.png', 'http_errors.txt', 'aria_snapshot.txt']) writeFileSync(out + '/' + stale, 'stale');
  mkdirSync(out + '/screenshots', { recursive: true });
  writeFileSync(out + '/screenshots/old.png', 'stale');
  await capture({ url: BASE, outDir: out, spins: 0, ...FAST });
  for (const stale of ['diagnostics.txt', 'diagnostics.png', 'http_errors.txt', 'aria_snapshot.txt', 'screenshots']) expect(existsSync(out + '/' + stale)).toBe(false);
});

// The screen walk needs the game as the run leaves it: open, loaded and in the asked language.
test('a step given by the caller gets the open page after the round, before it is closed', async ({}, testInfo) => {
  const seen = [];
  const beforeClose = async (page) => seen.push([page.url(), page.isClosed(), await page.locator('body').count()]);
  await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, beforeClose, ...FAST });
  expect(seen).toEqual([[BASE, false, 1]]);
});

test('--spins 0 captures only the handshake and initial_state', async ({}, testInfo) => {
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  const frames = readFrames(result.framesPath);
  expect(frames.some((f) => isAck(f, 'initial_state'))).toBe(true);
  expect(frames.some((f) => f.payload.includes('"spin"'))).toBe(false);
});

test('--aria-snapshot saves the accessibility tree and the frame list, redacted', async ({}, testInfo) => {
  // `session=` in the page URL, as in the real game's iframe URLs: the frame list must show session=R
  const result = await capture({ url: BASE + `?session=${HEX64}`, outDir: testInfo.outputPath('run'), spins: 0, ariaSnapshot: true, ...FAST });
  const file = result.framesPath.replace('frames.jsonl', 'aria_snapshot.txt');
  const text = readFileSync(file, 'utf8');
  expect(text).toContain('## level 0');
  expect(text).toContain('button "Spin"');
  expect(text).toContain('## frames');
  expect(text).not.toContain(HEX64);
});

test('while a human clicks through dialogs, aria snapshots are written every interval (evidence for automating them)', async ({}, testInfo) => {
  const result = await capture({
    url: BASE + '?splash=1',
    outDir: testInfo.outputPath('run'),
    spins: 1,
    ariaSnapshot: true,
    ariaIntervalMs: 250,
    ...FAST,
  });
  const text = readFileSync(result.framesPath.replace('frames.jsonl', 'aria_snapshot.txt'), 'utf8');
  expect(text).toMatch(/## t\+\d+s/);
  expect(text).toContain('button "Spin"');
});

test('observe mode: presses nothing, records frames and snapshots of every level while a person plays', async ({}, testInfo) => {
  const started = Date.now();
  const result = await capture({
    url: BASE + '?splash=1',
    outDir: testInfo.outputPath('run'),
    spins: 0,
    observeS: 1.5,
    ariaSnapshot: true,
    ariaIntervalMs: 300,
    log: () => {},
    keepScreenshots: true,
    ...FAST,
  });
  expect(Date.now() - started).toBeGreaterThan(1400); // the window stays open for the person
  const text = readFileSync(result.framesPath.replace('frames.jsonl', 'aria_snapshot.txt'), 'utf8');
  expect(text).toMatch(/## t\+\d+s level 0/);
  expect(text).toContain('dialog "Play"'); // nobody pressed Play: the observer is passive
  expect(readFrames(result.framesPath).some((f) => f.dir === 'out' && f.payload.includes('["spin",'))).toBe(false);
  expect(result.pressed).toEqual([]);
});

test('automatic start dialogs: cookies Reject, 18+, language EN + Apply, sound No, Play, then a spin (nothing by hand)', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  expect(result.pressed).toEqual(['cookies: Reject', 'age gate: 18+', 'language: en', 'language: Apply', 'sound: No', 'Play']);
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
});

test('the language is chosen by its code: --lang es presses the chip that starts with es, then Apply', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1', outDir: testInfo.outputPath('run'), spins: 1, lang: 'es', ...FAST });
  expect(result.pressed).toContain('language: es');
  expect(result.pressed).not.toContain('language: en');
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
});

test('Apply waits for the asked language: a chip that appears after Apply is still pressed first', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1&lateChips=1500', outDir: testInfo.outputPath('run'), spins: 1, lang: 'uk', ...FAST });
  expect(result.pressed).toEqual(['cookies: Reject', 'age gate: 18+', 'language: uk', 'language: Apply', 'sound: No', 'Play']);
});

test('a language outside the favourite chips is taken from the full list, then Apply', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1&moreLang=1', outDir: testInfo.outputPath('run'), spins: 1, lang: 'uk', ...FAST });
  expect(result.pressed).toEqual(['cookies: Reject', 'age gate: 18+', 'language: list', 'language: uk', 'language: Apply', 'sound: No', 'Play']);
});

test('a full list still loading its languages is waited for, not reported as missing the language', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1&moreLang=1&slowList=4500', outDir: testInfo.outputPath('run'), spins: 1, lang: 'uk', ...FAST });
  expect(result.pressed).toEqual(['cookies: Reject', 'age gate: 18+', 'language: list', 'language: uk', 'language: Apply', 'sound: No', 'Play']);
});

test('a language that is not on the window (xx) stops with a named error, not a hang', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?gate=1', outDir: testInfo.outputPath('run'), spins: 1, lang: 'xx', gateTimeoutS: 6, humanTimeoutS: 3, ...FAST })).rejects.toMatchObject({ code: 'LANG_NOT_FOUND', exitCode: 8 });
  // without the window on record nobody can say why the chip was not found
  expect(readFileSync(testInfo.outputPath('run', 'diagnostics.txt'), 'utf8')).toContain('Choose game language');
});

test('with --spins 0 the start dialogs are still pressed (the config is only sent after 18+) and the run stops after initial_state', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1', outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  expect(result.pressed).toContain('age gate: 18+');
  expect(readFrames(result.framesPath).some((f) => f.payload.includes('\"spin\"'))).toBe(false);
});

test('a screenshot the browser refuses is noted and the run goes on', async ({}, testInfo) => {
  let calls = 0;
  let taken = 0;
  const takeShot = async (page, options) => {
    calls += 1;
    if (calls === 1) throw new Error('Protocol error (Page.captureScreenshot): Unable to capture screenshot');
    await page.screenshot(options); // the real browser may refuse one too: count only what it gave
    taken += 1;
  };
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, keepScreenshots: true, takeShot, ...FAST });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
  expect(calls).toBeGreaterThan(1);
  expect(result.screenshots.length).toBe(taken);
  expect(taken).toBeGreaterThan(0);
  expect(readFileSync(testInfo.outputPath('run', 'console.txt'), 'utf8')).toContain('screenshot not taken');
});

test('screenshots go to a temp folder that is deleted at the end unless --keep-screenshots', async ({}, testInfo) => {
  const dropped = await capture({ url: BASE, outDir: testInfo.outputPath('drop'), spins: 1, ...FAST });
  expect(dropped.screenshots).toEqual([]);
  expect(existsSync(dropped.tempScreenshotsDir)).toBe(false);
  expect(existsSync(testInfo.outputPath('drop', 'screenshots'))).toBe(false);
  const kept = await capture({ url: BASE, outDir: testInfo.outputPath('keep'), spins: 1, keepScreenshots: true, ...FAST });
  expect(kept.screenshots.length).toBeGreaterThan(0);
  expect(kept.screenshots.every((file) => existsSync(file) && file.startsWith(testInfo.outputPath('keep')))).toBe(true);
  expect(existsSync(kept.tempScreenshotsDir)).toBe(false);
});

test('the Spin click is retried (with the dialogs re-checked) when no spin ACK follows the first click', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1&swallowFirstSpin=1', outDir: testInfo.outputPath('run'), spins: 1, actionTimeoutMs: 2500, ...FAST });
  expect(result.spinAttempts).toBe(2);
});

test('a Spin button covered by something that is not a dialog: the click times out, the retry runs and succeeds once it is free', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?coverSpin=2500', outDir: testInfo.outputPath('run'), spins: 1, actionTimeoutMs: 1200, ...FAST });
  expect(result.spinAttempts).toBeGreaterThanOrEqual(2);
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
});

test('the number of HTTP requests of the run is returned (measure a page load)', async ({}, testInfo) => {
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  expect(result.requests).toBeGreaterThan(0);
});

test('a slow human: the Spin click waits for the person (humanTimeoutS) while Play is pressed for them', async ({}, testInfo) => {
  const logs = [];
  const result = await capture({
    url: BASE + '?splash=1&slowPlay=1500',
    outDir: testInfo.outputPath('run'),
    spins: 1,
    humanTimeoutS: 20,
    log: (line) => logs.push(line),
    ...FAST,
  });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
  expect(logs.join('\n')).toMatch(/language|sound/i); // the person is told what to click
});

test('a frame over maxPayload is stored whole', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?big=1', outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  const big = readFrames(result.framesPath).find((f) => isAck(f, 'big'));
  expect(big).toBeTruthy();
  expect(big.payload.length).toBeGreaterThan(250000);
  expect(big.payload.endsWith('}}]')).toBe(true);
});

test('one spin press that sends two bets ends the run as a second bet', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?twoBets=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST })).rejects.toThrow(/sent 2 bets/);
});

test('a binary frame is redacted before it is written as base64', async ({}, testInfo) => {
  const result = await capture({ url: BASE + `?blob=${HEX64}`, outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  const binary = readFrames(result.framesPath).filter((f) => f.binary);
  const bytes = binary.map((f) => Buffer.from(f.payload, 'base64').toString('latin1')).join('');
  expect(binary.length).toBeGreaterThan(0);
  expect(bytes).toContain('"session":"R"');
  expect(bytes).not.toContain(HEX64);
});

test('redaction happens before the write: no session value in the file', async ({}, testInfo) => {
  const result = await capture({ url: BASE + `?s=${HEX64}`, outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  const text = readFileSync(result.framesPath, 'utf8');
  expect(text).not.toContain(HEX64);
  expect(text).toContain('User344094'); // the guest nickname is not a secret (D-027)
  expect(text).toContain('\\"session\\":\\"R\\"');
});

test('force_disconnect in the middle of a run sets kicked=true and stops', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?kickAfterSpin=1', outDir: testInfo.outputPath('run'), spins: 3, ...FAST });
  expect(result.kicked).toBe(true);
  const spinsSent = readFrames(result.framesPath).filter((f) => f.dir === 'out' && f.payload.includes('["spin",')).length;
  expect(spinsSent).toBe(1);
});

test('refuses to start when the echo server sends force_disconnect right on connect', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?kickNow=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST })).rejects.toMatchObject({
    code: 'KICKED_AT_START',
    exitCode: 4,
  });
});

test('refuses to start when the game URL is empty (exit code 2, no browser)', ({}, testInfo) => {
  const run = spawnSync(process.execPath, [CLI, '--out', testInfo.outputPath('run')], { env: { ...process.env, ATATA_GAME_URL: '' }, encoding: 'utf8' });
  expect(run.status).toBe(2);
  expect(run.stderr).toContain('NO_URL');
});

test('--wait-for-gate stops with exit code 3 when the game never opens (no retry loop)', async ({}, testInfo) => {
  const run = spawnSync(
    process.execPath,
    [CLI, '--out', testInfo.outputPath('gate'), '--wait-for-gate', '--page-url', BASE + '?nosocket=1', '--gate-timeout-s', '2', '--pace-ms', '0'],
    { encoding: 'utf8' },
  );
  expect(run.status).toBe(3);
  expect(run.stderr).toContain('GATE_TIMEOUT');
  // a failed gate leaves what is needed to see why: what was pressed, the aria tree of every level, one screenshot
  const diagnostics = readFileSync(testInfo.outputPath('gate', 'diagnostics.txt'), 'utf8');
  expect(diagnostics).toContain('pressed: []');
  expect(diagnostics).toContain('## level 0');
  expect(existsSync(testInfo.outputPath('gate', 'diagnostics.png'))).toBe(true);
});

test('stops at the first HTTP 429 (no retries)', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?limited=1&nosocket=1', outDir: testInfo.outputPath('run'), spins: 0, gateTimeoutS: 20, ...FAST })).rejects.toMatchObject({
    code: 'HTTP_STOP',
    exitCode: 5,
  });
});

test('a 403 on a static asset (image) is recorded as an observation and the run goes on; a 429 still stops', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?asset403=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
  expect(result.httpErrors).toEqual(['403 127.0.0.1:5399/missing.png']);
  expect(readFileSync(result.framesPath.replace('frames.jsonl', 'http_errors.txt'), 'utf8')).toContain('403 127.0.0.1:5399/missing.png');
});

test('a 403 on a texture loaded with fetch (.avif) is an asset observation too; a 403 on a .json still stops', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?fetch403=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
  expect(result.httpErrors).toEqual(['403 127.0.0.1:5399/assets/bonus-intro/mask.avif']);
  await expect(capture({ url: BASE + '?fetchjson403=1', outDir: testInfo.outputPath('run2'), spins: 1, ...FAST })).rejects.toMatchObject({ code: 'HTTP_STOP' });
});

test('an HTTP 429 that arrives after initial_state also stops the run with an error (never a silent exit 0)', async ({}, testInfo) => {
  await expect(
    capture({ url: BASE + '?splash=1&limitedOnPlay=1', outDir: testInfo.outputPath('run'), spins: 2, ...FAST }),
  ).rejects.toMatchObject({ code: 'HTTP_STOP', exitCode: 5 });
});

test('an HTTP 429 during the pause before Spin means Spin is not pressed', async ({}, testInfo) => {
  const outDir = testInfo.outputPath('run');
  await expect(capture({ url: BASE + '?limitedInPause=1500', outDir, spins: 1, paceMs: 4000 })).rejects.toMatchObject({ code: 'HTTP_STOP' });
  expect(readFrames(testInfo.outputPath('run', 'frames.jsonl')).filter((f) => f.dir === 'out' && f.payload.includes('["spin"'))).toEqual([]);
});

test('stops when the request budget of one run is used up', async ({}, testInfo) => {
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 5, maxRequestsPerRun: 6, ...FAST })).rejects.toMatchObject({
    code: 'BUDGET',
    exitCode: 5,
  });
});

test('a missing Spin button fails loudly instead of passing', async ({}, testInfo) => {
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, spinName: 'NoSuchButton', actionTimeoutMs: 1500, ...FAST })).rejects.toMatchObject({
    code: 'NO_SPIN_ACK',
  });
});

test('--device opens the page as that phone, in the portrait or landscape size (REL-10)', async ({}, testInfo) => {
  for (const [device, size] of [['iPhone 13', /390x/], ['iPhone 13 landscape', /750x/]]) {
    const out = testInfo.outputPath(device.replaceAll(' ', '_'));
    const run = spawnSync(process.execPath, [CLI, '--out', out, '--spins', '0', '--pace-ms', '0', '--device', device], {
      env: { ...process.env, ATATA_GAME_URL: BASE + '?size=1' },
      encoding: 'utf8',
      timeout: 60000,
    });
    expect(run.status).toBe(0);
    const sent = readFrames(out + '/frames.jsonl').find((f) => f.dir === 'out' && f.payload.includes('"initial_state"'));
    expect(sent.payload).toMatch(size);
  }
});

test('an unknown device name is refused by name', async ({}, testInfo) => {
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), device: 'Nokia 3310', ...FAST })).rejects.toThrow('BAD_ARG');
});

test('--max-requests lowers or raises the request limit of one run (D-031)', async ({}, testInfo) => {
  const run = spawnSync(process.execPath, [CLI, '--out', testInfo.outputPath('run'), '--spins', '0', '--pace-ms', '0', '--max-requests', '1'], {
    env: { ...process.env, ATATA_GAME_URL: BASE },
    encoding: 'utf8',
    timeout: 60000,
  });
  expect(run.status).toBe(5);
  expect(run.stderr).toContain('BUDGET: more than 1 requests in this run');
});

test('the CLI prints the request count of the run (the inventory logs it per slot, D-023)', async ({}, testInfo) => {
  const run = spawnSync(process.execPath, [CLI, '--out', testInfo.outputPath('run'), '--spins', '0', '--pace-ms', '0'], {
    env: { ...process.env, ATATA_GAME_URL: BASE },
    encoding: 'utf8',
    timeout: 60000,
  });
  expect(run.status).toBe(0);
  expect(JSON.parse(run.stdout.trim().split('\n').at(-1)).requests).toBeGreaterThan(0);
});

const cli = (args, url) =>
  spawnSync(process.execPath, [CLI, ...args], { env: { ...process.env, ATATA_GAME_URL: url }, encoding: 'utf8', timeout: 60000 });

test('a kick in the middle of a run is a failed run for the command line, not exit 0', async ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--spins', '3', '--pace-ms', '0'], BASE + '?kickAfterSpin=1');
  expect(run.status).toBe(4);
  expect(run.stderr).toContain('KICKED: force_disconnect');
});

test('a frame that only quotes force_disconnect is not a kick', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?quoteKick=1', outDir: testInfo.outputPath('run'), spins: 2, ...FAST });
  expect(result.kicked).toBe(false);
  expect(result.spinAttempts).toBe(2);
});

test('a slow spin ACK never gets a second bet: the tool waits for the one it sent', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?slowAck=2500', outDir: testInfo.outputPath('run'), spins: 1, actionTimeoutMs: 1000, ...FAST });
  const sent = readFrames(result.framesPath).filter((f) => f.dir === 'out' && f.payload.includes('["spin",'));
  expect(sent).toHaveLength(1);
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
});

test('a flag without a usable number is refused before anything is opened', ({}, testInfo) => {
  for (const args of [['--spins'], ['--max-requests', 'many'], ['--pace-ms', '--headed'], ['--spins', '-1'], ['--max-requests', '0']]) {
    const run = cli(['--out', testInfo.outputPath('run'), ...args], BASE);
    expect(run.status, args.join(' ')).toBe(2);
    expect(run.stderr).toContain('BAD_ARG');
  }
});

test('when every start dialog was passed but initial_state never came, the error says so', async ({}, testInfo) => {
  await expect(
    capture({ url: BASE + '?gate=1&nosocket=1', outDir: testInfo.outputPath('run'), waitForGate: true, frameChain: [], gateTimeoutS: 8, ...FAST }),
  ).rejects.toMatchObject({ code: 'NO_INITIAL_STATE', exitCode: 6 });
});

test('a token in the path of a failed asset is not written to http_errors.txt', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?tokenAsset=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  const written = readFileSync(result.framesPath.replace('frames.jsonl', 'http_errors.txt'), 'utf8');
  expect(written).toContain('token=R');
  expect(written + result.httpErrors.join(' ')).not.toContain('abc123def456');
});

const BUY = ['Buy bonus', 'STORM SPINS', 'Buy'];
const spinsSent = (framesPath) => readFrames(framesPath).filter((f) => f.dir === 'out' && f.payload.includes('["spin",'));

test('--press buys the bonus with one click per name and waits for its long end', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&bonusMs=3000', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, actionTimeoutMs: 1500, ...FAST });
  expect(spinsSent(result.framesPath)).toHaveLength(1);
  expect(spinsSent(result.framesPath)[0].payload).toContain('"mode":"bonus"');
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'round_finished'))).toBe(true);
  expect(result.pressed).toEqual(['press: Buy bonus', 'press: STORM SPINS', 'press: Buy']);
});

test('a bonus that outlasts the bonus wait fails loudly and keeps the frames', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&bonusMs=60000', outDir: out, spins: 0, press: BUY, actionTimeoutMs: 1500, bonusWaitS: 2, ...FAST }),
  ).rejects.toMatchObject({ code: 'NO_ROUND_FINISHED' });
  expect(readFrames(out + '/frames.jsonl').some((f) => isAck(f, 'spin'))).toBe(true);
});

// Whether Gamble is offered after a bought bonus can only be seen on the screen once the round is over.
test('a run keeps how the game looks when its round is over', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  const result = await capture({ url: BASE + '?buy=1&bonusMs=1000', outDir: out, spins: 0, press: BUY, actionTimeoutMs: 1500, ariaSnapshot: true, keepScreenshots: true, ...FAST });
  expect(result.screenshots.filter((file) => file.endsWith('round_over.png'))).toHaveLength(1);
  expect(readFileSync(out + '/aria_snapshot.txt', 'utf8')).toContain('## round over');
});

test('a name to press that is not on the screen is a named failure, and nothing is bought', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1', outDir: out, spins: 0, press: ['Buy bonus', 'NO SUCH TILE', 'Buy'], actionTimeoutMs: 1500, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_NOT_FOUND', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('--press on the command line takes names split by |', async ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--spins', '0', '--pace-ms', '0', '--press', BUY.join('|')], BASE + '?buy=1');
  expect(run.status).toBe(0);
  expect(spinsSent(testInfo.outputPath('run', 'frames.jsonl'))).toHaveLength(1);
});

// A purchase is a bet that is never taken back, so it asks for whole names: the tile is "STORM SPINS 7.50".
test('exactPress takes no part of a name, and nothing is bought', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1', outDir: out, spins: 0, press: BUY, exactPress: true, actionTimeoutMs: 1500, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_NOT_FOUND', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('exactPress presses neither of two buttons with the same name', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&sameName=1', outDir: out, spins: 0, press: ['Buy bonus', 'STORM SPINS 7.50', 'Buy'], exactPress: true, actionTimeoutMs: 1500, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_AMBIGUOUS', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('a phone profile and a viewport are refused together, or the viewport would be ignored in silence', async ({}, testInfo) => {
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), device: 'iPhone 13', viewport: '800x600', ...FAST })).rejects.toThrow('--device');
});

test('--exact-press on the command line buys by whole names', async ({}, testInfo) => {
  const names = 'Buy bonus|STORM SPINS 7.50|Buy';
  const run = cli(['--out', testInfo.outputPath('run'), '--spins', '0', '--pace-ms', '0', '--exact-press', '--press', names], BASE + '?buy=1');
  expect(run.status).toBe(0);
  expect(spinsSent(testInfo.outputPath('run', 'frames.jsonl'))).toHaveLength(1);
});

test('a window that opens inside the bonus is pressed, so the round can end', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&bonusIntro=1&intro=1', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, actionTimeoutMs: 3000, bonusWaitS: 10, ...FAST });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'round_finished'))).toBe(true);
  expect(result.pressed.filter((p) => p === 'intro: START')).toHaveLength(2);
});

test('a press written as @x,y clicks that point of a fixed viewport (a canvas button has no working name)', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&size=1', outDir: testInfo.outputPath('run'), spins: 0, viewport: '800x600', press: ['@750,580', 'STORM SPINS', 'Buy'], actionTimeoutMs: 1500, ...FAST });
  expect(readFrames(result.framesPath).find((f) => f.dir === 'out' && f.payload.includes('"initial_state"')).payload).toContain('800x600');
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

test('a viewport or a point that cannot be read is refused', ({}, testInfo) => {
  for (const args of [['--viewport', 'big'], ['--press', '@12']]) {
    const run = cli(['--out', testInfo.outputPath('run'), ...args], BASE);
    expect(run.status, args.join(' ')).toBe(2);
    expect(run.stderr).toContain('BAD_ARG');
  }
});

for (const gap of [1500, 4500]) {
  // 4500: a game that loads longer than the quiet time, with no window on the screen
  test(`presses wait until the game is playable, also with ${gap} ms before the next start window`, async ({}, testInfo) => {
    const result = await capture({ url: BASE + `?gate=1&buy=1&soundGap=${gap}`, outDir: testInfo.outputPath('run'), spins: 0, press: BUY, waitForGate: true, frameChain: [], actionTimeoutMs: 3000, ...FAST });
    expect(result.pressed.slice(0, result.pressed.indexOf('press: Buy bonus'))).toContain('sound: No');
    expect(spinsSent(result.framesPath)).toHaveLength(1);
  });
}

test('screenshots are in page pixels, so a point read from them is the point to press', async ({}, testInfo) => {
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 0, device: 'iPhone 13', keepScreenshots: true, ...FAST });
  expect(readFileSync(result.screenshots[0]).readUInt32BE(16)).toBe(390); // PNG width; the phone draws 3 device pixels per page pixel
});

test('a visible window is always full screen', async ({}, testInfo) => {
  // The virtual screen of a Linux runner has no window manager: nothing can maximise a window there.
  test.skip(!!process.env.CI && process.platform === 'linux', 'no window manager on the CI screen; runs on every local run');
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 0, headed: true, ...FAST });
  const [inner, available] = result.window;
  expect(inner).toBeGreaterThanOrEqual(available - 20);
});

test('a fixed page size is refused for a visible window: the page would not fit it and buttons fall off the screen', async ({}, testInfo) => {
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), headed: true, viewport: '1280x800', ...FAST })).rejects.toThrow('BAD_ARG');
});

test('--video records the page of the run into a folder outside the evidence, also when the run fails', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  const videos = testInfo.outputPath('videos');
  const result = await capture({ url: BASE, outDir: out, spins: 1, video: videos, ...FAST });
  expect(result.video.startsWith(videos)).toBe(true);
  expect(readFileSync(result.video).length).toBeGreaterThan(1000);
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run2'), video: videos, spinName: 'NoSuchButton', actionTimeoutMs: 1000, ...FAST })).rejects.toMatchObject({ code: 'NO_SPIN_ACK' });
  expect(readdirSync(videos).filter((f) => f.endsWith('.webm'))).toHaveLength(2);
});

test('a video folder inside the evidence folder is refused: a video cannot be checked for secrets', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(capture({ url: BASE, outDir: out, video: out + '/video', ...FAST })).rejects.toThrow('BAD_ARG');
});

test('--press without --spins makes no further bet after the bought round', async ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--pace-ms', '0', '--press', BUY.join('|')], BASE + '?buy=1');
  expect(run.status).toBe(0);
  expect(spinsSent(testInfo.outputPath('run', 'frames.jsonl'))).toHaveLength(1);
});

test('--press together with spins is refused: a late bought spin could be followed by a second bet', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?buy=1', outDir: testInfo.outputPath('run'), spins: 1, press: BUY, ...FAST })).rejects.toThrow('BAD_ARG');
});

test('a folder that already holds a capture is refused: its evidence is never overwritten', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await capture({ url: BASE, outDir: out, spins: 1, ...FAST });
  const before = readFileSync(out + '/frames.jsonl', 'utf8');
  await expect(capture({ url: BASE, outDir: out, spins: 0, ...FAST })).rejects.toThrow('BAD_ARG');
  expect(readFileSync(out + '/frames.jsonl', 'utf8')).toBe(before);
});

test('a button with 18 outside the age window is not taken for the age gate', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?gate=1&decoy18=1', outDir: testInfo.outputPath('run'), spins: 0, waitForGate: true, frameChain: [], gateTimeoutS: 8, ...FAST });
  expect(result.pressed).toContain('age gate: 18+');
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'initial_state'))).toBe(true);
});

test('presses that were followed by no bet are reported', async ({}, testInfo) => {
  const logs = [];
  await capture({ url: BASE + '?buy=1', outDir: testInfo.outputPath('run'), spins: 0, press: ['Buy bonus'], ...FAST, log: (line) => logs.push(line) });
  expect(logs.join('\n')).toContain('No spin request followed the presses');
});

test('a press that cannot be done is a named failure and leaves diagnostics to see why', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&coverBuy=1', outDir: out, spins: 0, press: ['Buy bonus'], actionTimeoutMs: 1200, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_FAILED', exitCode: 7 });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
  expect(readFileSync(out + '/diagnostics.txt', 'utf8')).toContain('## level 0');
});

test('a connection cut after the spin: the game reconnects, it is recorded, and no second bet is made', async ({}, testInfo) => {
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, dropAfterSpinMs: 200, ...FAST });
  expect(result.reconnected).toBe(true);
  const frames = readFrames(result.framesPath);
  expect(frames.filter((f) => isAck(f, 'initial_state'))).toHaveLength(2);
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

test('a connection cut during a bought bonus: reconnect recorded, one bought round only', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&bonusMs=1500', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, dropAfterSpinMs: 300, actionTimeoutMs: 3000, ...FAST });
  expect(result.reconnected).toBe(true);
  expect(spinsSent(result.framesPath)).toHaveLength(1);
  expect(readFrames(result.framesPath).filter((f) => isAck(f, 'initial_state'))).toHaveLength(2);
});

// The live failure of 2026-12-22: Milk Runners opens its bought bonus with a "Play" window, the same name as the start screen.
for (const windows of [1, 2]) {
  test(`a bonus window named like the start screen is pressed every time it opens (${windows}), so the round ends`, async ({}, testInfo) => {
    const result = await capture({ url: BASE + `?splash=1&buy=1&introPlay=${windows}`, outDir: testInfo.outputPath('run'), spins: 0, press: BUY, bonusWaitS: 20, ...FAST });
    expect(result.pressed.filter((name) => name === 'Play')).toHaveLength(1 + windows);
    expect(readFrames(result.framesPath).some((f) => isAck(f, 'round_finished'))).toBe(true);
  });
}

test('a window the tool does not know ends the run as STALL, with the window named and diagnostics', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&introNext=1', outDir: out, spins: 0, press: BUY, bonusWaitS: 60, stallS: 4, ...FAST }),
  ).rejects.toMatchObject({ code: 'STALL', exitCode: 7, message: expect.stringMatching(/bonus.*Next/) });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('every step and the waiting are reported while the run goes on', async ({}, testInfo) => {
  const logs = [];
  await capture({ url: BASE + '?buy=1&bonusMs=2500', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, heartbeatS: 1, ...FAST, log: (line) => logs.push(line) });
  const text = logs.join('\n');
  for (const step of [/step: game open/, /step: pressed Buy$/m, /step: spin sent/, /step: bonus started/, /waiting: round_finished \d+ s/, /step: round finished/]) {
    expect(text).toMatch(step);
  }
});

test('the wait for the game to open is not silent', async ({}, testInfo) => {
  const logs = [];
  await expect(
    capture({ url: BASE + '?nosocket=1', outDir: testInfo.outputPath('run'), spins: 0, waitForGate: true, frameChain: [], gateTimeoutS: 3, heartbeatS: 1, ...FAST, log: (line) => logs.push(line) }),
  ).rejects.toThrow();
  expect(logs.join('\n')).toMatch(/step: opening the browser[\s\S]*waiting: game open \d+ s/);
});

test('a window that stands in front of Spin is reported while it is waited for', async ({}, testInfo) => {
  const logs = [];
  await capture({ url: BASE + '?dialogFor=2600', outDir: testInfo.outputPath('run'), spins: 1, heartbeatS: 1, ...FAST, log: (line) => logs.push(line) });
  expect(logs.join('\n')).toMatch(/waiting: a clear screen \d+ s/);
});

test('a window before the bonus buy is reported while it is waited for', async ({}, testInfo) => {
  const logs = [];
  await capture({ url: BASE + '?buy=1&dialogFor=2600', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, heartbeatS: 1, ...FAST, log: (line) => logs.push(line) });
  expect(logs.join('\n')).toMatch(/waiting: a quiet screen \d+ s/);
});

test('a failed run names its error in the result line for the caller', ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--viewport', 'wide'], BASE);
  expect(run.status).toBe(2);
  expect(JSON.parse(run.stdout.trim().split('\n').at(-1)).error).toMatch(/^BAD_ARG: --viewport/);
});

test('a bonus window that does not close ends as STALL, however often it is pressed', async ({}, testInfo) => {
  await expect(
    capture({ url: BASE + '?buy=1&deadPlay=1', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, bonusWaitS: 30, stallS: 5, ...FAST }),
  ).rejects.toMatchObject({ code: 'STALL' });
});

test('a round that does not come back after a reconnect is a failed run, not a quiet success', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&introNext=1', outDir: out, spins: 0, press: BUY, dropAfterSpinMs: 600, bonusWaitS: 30, stallS: 4, ...FAST }),
  ).rejects.toMatchObject({ code: 'STALL' });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('a press list cannot bet twice: the press after a bet has left is refused', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1', outDir: out, spins: 0, press: [...BUY, 'Spin'], actionTimeoutMs: 3000, ...FAST }),
  ).rejects.toMatchObject({ code: 'SECOND_BET', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(1);
});

test('a game that does not come back after the cut is a failed run, not a captured one', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?noReconnect=1', outDir: out, spins: 1, dropAfterSpinMs: 200, reconnectWaitS: 3, ...FAST }),
  ).rejects.toMatchObject({ code: 'NOT_RECONNECTED', exitCode: 9 });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('a name that fits two buttons is not pressed: it could be the wrong bet', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&twin=1', outDir: out, spins: 0, press: BUY, actionTimeoutMs: 5000, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_AMBIGUOUS', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('the exact name is waited for before a part of a name is taken', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&lateConfirm=1500', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, actionTimeoutMs: 8000, ...FAST });
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

test('a video folder inside the evidence folder is refused even when its name starts with two dots', ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  const run = cli(['--out', out, '--video', out + '/..videos'], BASE);
  expect(run.status).toBe(2);
  expect(run.stderr).toContain('--video must be outside');
});

test('a browser that does not start leaves no temporary folder behind', ({}, testInfo) => {
  const temp = () => readdirSync(os.tmpdir()).filter((name) => name.startsWith('ws_capture_'));
  const before = temp();
  const run = spawnSync(process.execPath, [CLI, '--out', testInfo.outputPath('run')], {
    env: { ...process.env, ATATA_GAME_URL: BASE, PLAYWRIGHT_BROWSERS_PATH: testInfo.outputPath('no_browsers') },
    encoding: 'utf8',
    timeout: 60000,
  });
  expect(run.status).not.toBe(0);
  expect(temp()).toEqual(before);
});

test('a plain round that stands still after the reconnect is a failed run', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  // The answer comes after the cut, so this page never learns of it and never finishes the round.
  await expect(
    capture({ url: BASE + '?slowAck=3000', outDir: out, spins: 1, dropAfterSpinMs: 200, actionTimeoutMs: 4000, stallS: 4, bonusWaitS: 30, ...FAST }),
  ).rejects.toMatchObject({ code: 'STALL', exitCode: 7 });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('a kick that arrives during the reconnect is reported as a kick, not as a game that did not come back', async ({}, testInfo) => {
  const url = BASE + `?kickOnReconnect=1&s=kick-${Date.now()}`;
  const result = await capture({ url, outDir: testInfo.outputPath('run'), spins: 1, dropAfterSpinMs: 200, reconnectWaitS: 8, ...FAST });
  expect(result.kicked).toBe(true);
});

test('a button with the exact name that cannot be pressed yet is waited for, never replaced by a longer name', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1&disabledExact=1', outDir: out, spins: 0, press: BUY, actionTimeoutMs: 5000, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_NOT_FOUND', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('a cut asked for a run with no bet is refused: it would be skipped without a word', ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--drop-after-spin', '100', '--spins', '0'], BASE);
  expect(run.status).toBe(2);
  expect(run.stderr).toContain('--drop-after-spin needs a bet');
});

test('a round whose answer was lost with the cut is given the time a bonus needs: its content is unknown', async ({}, testInfo) => {
  const url = BASE + '?slowAck=3000&restoreMs=5000';
  const result = await capture({ url, outDir: testInfo.outputPath('run'), spins: 1, dropAfterSpinMs: 200, actionTimeoutMs: 3000, bonusWaitS: 20, ...FAST });
  expect(result.roundOpenAtCut).toBe(true);
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'round_finished'))).toBe(true);
});

test('a round that had ended before the cut is said to be so: the run proves the reconnect, not a restored round', async ({}, testInfo) => {
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, dropAfterSpinMs: 1500, ...FAST });
  expect(result.reconnected).toBe(true);
  expect(result.roundOpenAtCut).toBe(false);
});

test('a part of a name never starts inside a number: "10 USD" is not "110 USD"', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1', outDir: out, spins: 0, press: ['Buy bonus', '50'], actionTimeoutMs: 5000, ...FAST }),
  ).rejects.toMatchObject({ code: 'PRESS_NOT_FOUND', exitCode: 7 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('a cut asked for and no bet after the presses is a failed run, not a quiet success', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?buy=1', outDir: out, spins: 0, press: ['Buy bonus'], dropAfterSpinMs: 200, ...FAST }),
  ).rejects.toMatchObject({ code: 'NO_SPIN_ACK', exitCode: 7 });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('an element with the exact name that nobody can see does not stop the real button from being pressed', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&ghost=1', outDir: testInfo.outputPath('run'), spins: 0, press: BUY, actionTimeoutMs: 8000, ...FAST });
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

// XBR1: the vacancy asks for more than one browser. Chromium is the default; the same run goes through the others.
for (const browserName of ['firefox', 'webkit', 'msedge']) {
  test(`the same capture runs in ${browserName} and says which browser it was`, async ({}, testInfo) => {
    const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, browserName, ...FAST });
    expect(spinsSent(result.framesPath)).toHaveLength(1);
    expect(readFrames(result.framesPath).some((f) => isAck(f, 'round_finished'))).toBe(true);
    expect(result.browser).toMatch(new RegExp(`^${browserName} \\d+`));
  });
}

test('a phone profile in Firefox works although Firefox has no mobile mode', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?size=1', outDir: testInfo.outputPath('run'), spins: 1, browserName: 'firefox', device: 'iPhone 13', ...FAST });
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

test('an unknown browser is refused', ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--browser', 'opera'], BASE);
  expect(run.status).toBe(2);
  expect(run.stderr).toContain('--browser is chromium, firefox, webkit or msedge');
});

// REC2: the same session opened in a second window. The first window must be told to leave; the run records it.
for (const single of [true, false]) {
  test(`a second window of the session ${single ? 'takes the game over and the first is kicked' : 'leaves the first alone, and the run says so'}`, ({}, testInfo) => {
    const url = BASE + `?s=two-${single}-${Date.now()}${single ? '&single=1' : ''}`;
    const run = cli(['--out', testInfo.outputPath('run'), '--spins', '1', '--second-window'], url);
    expect(run.status).toBe(0);
    expect(run.stdout).toContain(`"firstKicked":${single}`);
  });
}

test('with no bet the second window is opened once the game is ready', ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--spins', '0', '--second-window'], BASE + `?s=zero-${Date.now()}&single=1`);
  expect(run.status).toBe(0);
  expect(run.stdout).toContain('"firstKicked":true');
});

for (const [kind, status, word] of [['drop', 7, 'SECOND_WINDOW_FAILED'], ['limit', 5, 'HTTP 429'], ['quiet', 7, 'SECOND_WINDOW_NOT_CONNECTED']]) {
  test(`a second window that ${kind === 'drop' ? 'cannot load' : kind === 'limit' ? 'is rate limited' : 'never connects'} is not a passed check`, ({}, testInfo) => {
    const session = `${kind}-${Date.now()}`;
    const run = cli(['--out', testInfo.outputPath('run'), '--spins', '1', '--second-window'], BASE + `?s=${session}&secondLoad=${kind}`);
    expect(run.status).toBe(status);
    expect(run.stdout + run.stderr).toContain(word);
    expect(run.stdout + run.stderr).not.toContain(session); // the game address holds the session: it is never printed
  });
}

test('--second-window with --observe-s is refused: the check would be skipped', ({}, testInfo) => {
  const run = cli(['--out', testInfo.outputPath('run'), '--second-window', '--observe-s', '1'], BASE);
  expect(run.status).toBe(2);
  expect(run.stderr).toContain('--second-window cannot be used with --observe-s');
});

// Live, night of 2026-12-22: on a phone profile Spin was behind a cut-off window and the run waited the 300 s meant for a person.
test('a Spin that cannot be clicked on a screen that stands still ends as STALL, not after the long wait', async ({}, testInfo) => {
  test.setTimeout(100000);
  const out = testInfo.outputPath('run');
  const began = Date.now();
  await expect(
    capture({ url: BASE + '?coverSpin=600000', outDir: out, spins: 1, humanTimeoutS: 60, actionTimeoutMs: 2000, stallS: 4, ...FAST }),
  ).rejects.toMatchObject({ code: 'STALL', exitCode: 7 });
  expect(Date.now() - began).toBeLessThan(30000);
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(0);
});

test('a start window that is still there after its button was pressed is pressed again', async ({}, testInfo) => {
  test.setTimeout(90000);
  const result = await capture({ url: BASE + '?gate=1&deafAge=1', outDir: testInfo.outputPath('run'), spins: 1, gateTimeoutS: 40, ...FAST });
  expect(result.pressed.filter((name) => name === 'age gate: 18+'), `pressed: ${result.pressed.join(' | ')}`).toHaveLength(2);
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

// Live, iPhone profile 2026-12-22: without a window the game was drawn in software and answered no click in time.
test('a run without a window draws WebGL on the graphics card', async ({}, testInfo) => {
  test.skip(process.platform !== 'win32', 'the flags name Direct3D: Windows only');
  const result = await capture({ url: BASE + '?gl=1', outDir: testInfo.outputPath('run'), spins: 0, ...FAST });
  const sent = readFrames(result.framesPath).find((f) => f.dir === 'out' && f.payload.includes('renderer'));
  expect(sent.payload).toMatch(/NVIDIA|Intel|AMD|Radeon|GeForce/);
  expect(sent.payload).not.toMatch(/SwiftShader|Basic Render/);
});

// Live, iPhone profile 2026-12-22: the Play button was never pressed and the run said nothing about why.
test('a start window whose button cannot be clicked says why in the diagnostics', async ({}, testInfo) => {
  test.setTimeout(90000);
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?gate=1&coverPlay=1', outDir: out, spins: 1, gateTimeoutS: 40, humanTimeoutS: 5, actionTimeoutMs: 1500, stallS: 4, ...FAST }),
  ).rejects.toThrow();
  const why = readFileSync(out + '/diagnostics.txt', 'utf8');
  expect(why).toMatch(/## window clicks that failed\nPlay: .*intercepts pointer events/);
  expect(why).not.toContain('zz99fake88');
});

// Proofreading (2026-12-22): the Spanish errors sat below the fold, so no screenshot showed them.
test('a see: step brings the named text into view and says so', async ({}, testInfo) => {
  test.setTimeout(90000);
  const result = await capture({ url: BASE + '?long=1', outDir: testInfo.outputPath('run'), spins: 0, press: ['see:a el calcetin'], ...FAST });
  expect(result.pressed).toContain('press: see:a el calcetin');
  expect(readFrames(result.framesPath).some((f) => f.dir === 'out' && f.payload.includes('["seen"'))).toBe(true);
});

test('a see: step for a text that is not there is a failed run', async ({}, testInfo) => {
  test.setTimeout(90000);
  await expect(capture({ url: BASE + '?long=1', outDir: testInfo.outputPath('run'), spins: 0, press: ['see:no such line'], actionTimeoutMs: 1500, ...FAST })).rejects.toThrow(/no text "no such line"/);
});

test('a see: step without a text is refused', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?long=1', outDir: testInfo.outputPath('run'), spins: 0, press: ['see: '], ...FAST })).rejects.toThrow(/see: needs a text/);
});

// Live, 2026-12-22 (Milk in Armenian): the Play button says its own word, so the run stayed on the splash screen.
test('the Play button is pressed in Armenian too', async ({}, testInfo) => {
  test.setTimeout(90000);
  const word = encodeURIComponent('Խաղալ');
  const result = await capture({ url: BASE + '?gate=1&playWord=' + word, outDir: testInfo.outputPath('run'), spins: 1, lang: 'hy', gateTimeoutS: 40, ...FAST });
  expect(result.pressed).toContain('Play');
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

// Live, WebKit 2026-12-22: the 18+ window stayed after three presses and nothing said whether the page had broken.
test('a failed start says what errors the page raised, without the session', async ({}, testInfo) => {
  test.setTimeout(90000);
  const out = testInfo.outputPath('run');
  await expect(capture({ url: BASE + '?gate=1&deafAge=always&pageError=1', outDir: out, spins: 1, waitForGate: true, gateTimeoutS: 12, ...FAST })).rejects.toThrow(/did not open/);
  const text = readFileSync(out + '/diagnostics.txt', 'utf8');
  expect(text).toContain('uncaught: boom from the page');
  expect(text).toContain('console: asset failed');
  expect(text).not.toContain('abc123');
  expect(text).not.toContain('fakefake77');
});

// Live, night of 2026-12-22 (Milk and Santa's in Spanish): the sound window and Play have no English word.
test('the start windows are passed in Spanish too', async ({}, testInfo) => {
  test.setTimeout(90000);
  const result = await capture({ url: BASE + '?gate=1&spanish=1', outDir: testInfo.outputPath('run'), spins: 1, lang: 'es', gateTimeoutS: 40, ...FAST });
  expect(result.pressed).toContain('sound: No');
  expect(result.pressed).toContain('Play');
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

test('a translation file that answers 403 is written down as a missing file and the run goes on', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?noTranslation=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  expect(spinsSent(result.framesPath)).toHaveLength(1);
  expect(result.httpErrors).toEqual(['403 127.0.0.1:5399/translations/lang_hy.json']);
});

// Live 2026-12-22: the tester's internet dropped and the run read as "the game would not take a spin".
test('a run that failed because the network was gone says so, not that the game failed', async ({}, testInfo) => {
  test.setTimeout(90000);
  await expect(
    capture({ url: BASE + '?slowAck=600000&offline=1', outDir: testInfo.outputPath('run'), spins: 1, actionTimeoutMs: 2000, stallS: 6, ...FAST }),
  ).rejects.toMatchObject({ code: 'NETWORK_LOST', exitCode: 10, message: expect.stringContaining('ERR_INTERNET_DISCONNECTED') });
});

// The proofreading tool needs the address of each slot's language files; the run that loads one says it.
test('a run notes which translation files the game asked for and how they answered', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await capture({ url: BASE + '?noTranslation=1', outDir: out, spins: 1, ...FAST });
  expect(readFileSync(out + '/translations.txt', 'utf8')).toBe('403 127.0.0.1:5399/translations/lang_hy.json\n');
});

// A reconnect claim needs proof on disk: a round that had ended before the cut restores nothing.
test('a cut run records whether the round was still open and whether the game came back', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  const result = await capture({ url: BASE, outDir: out, spins: 1, dropAfterSpinMs: 200, ...FAST });
  const saved = JSON.parse(readFileSync(out + '/reconnect.json', 'utf8'));
  expect(saved).toEqual({ roundOpenAtCut: result.roundOpenAtCut, reconnected: true });
  expect(typeof result.roundOpenAtCut).toBe('boolean');
});

// The vacancy names the Console: a run that passed must not lose what the page complained about.
test('a run that passed keeps the console errors of the page, without the session', async ({}, testInfo) => {
  test.setTimeout(90000);
  const out = testInfo.outputPath('run');
  await capture({ url: BASE + '?gate=1&pageError=1', outDir: out, spins: 1, gateTimeoutS: 40, ...FAST });
  const text = readFileSync(out + '/console.txt', 'utf8');
  expect(text).toContain('uncaught: boom from the page');
  expect(text).not.toContain('abc123');
  expect(text).not.toContain('fakefake77');
});

test('a run with no page errors says so', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await capture({ url: BASE, outDir: out, spins: 1, ...FAST });
  expect(readFileSync(out + '/console.txt', 'utf8')).toBe('(none)\n');
});

test('a server error is recorded and does not stop the run', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?broken=1', outDir: testInfo.outputPath('run'), spins: 1, ...FAST });
  expect(readFileSync(result.framesPath.replace('frames.jsonl', 'http_errors.txt'), 'utf8')).toContain('500 127.0.0.1:5399/broken/api');
  expect(spinsSent(result.framesPath)).toHaveLength(1);
});

// Live on an emulated Android 2026-12-22: with no window to click in, a stuck dialog was waited for 300 s.
test('without a window nobody can close a dialog, so it is not waited for as a person', async ({}, testInfo) => {
  test.setTimeout(150000);
  const began = Date.now();
  const out = testInfo.outputPath('run');
  await expect(
    capture({ url: BASE + '?dialogFor=600000', outDir: out, spins: 1, waitForGate: true, gateTimeoutS: 20, actionTimeoutMs: 3000, ...FAST }),
  ).rejects.toThrow();
  expect(Date.now() - began).toBeLessThan(90000); // far under the 300 s a person is given; measured 47 s
  expect(existsSync(testInfo.outputPath('run', 'diagnostics.png'))).toBe(true);
});

// Joker Coin (2026-12-23): every bought free spin waits for the player's Spin press; the round ends after the last one.
const MANUAL = { spins: 0, press: BUY, manualSpins: true, manualAfterS: 1, stallS: 4, heartbeatS: 1, bonusWaitS: 30, actionTimeoutMs: 1500, ...FAST };
const byHand = (lines) => lines.filter((line) => /free spin started by hand/.test(line));

test('--manual-spins starts the free spins that wait for the player, with no new bet, and records each press', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&manualFs=3', outDir: testInfo.outputPath('run'), ...MANUAL });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'round_finished'))).toBe(true);
  expect(spinsSent(result.framesPath)).toHaveLength(1);
  expect(result.pressed.filter((p) => p === 'free spin: Spin')).toHaveLength(3);
});

test('a free spin Spin that cannot be clicked says why in the STALL', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?buy=1&manualFs=3&coverFs=1', outDir: testInfo.outputPath('run'), ...MANUAL }))
    .rejects.toThrow(/the free spin press failed: .*intercepts pointer events/);
});

test('with two buttons named Spin the free spins are started by the one that can be clicked', async ({}, testInfo) => {
  const result = await capture({ url: BASE + '?buy=1&manualFs=2&twoSpins=1', outDir: testInfo.outputPath('run'), ...MANUAL });
  expect(result.pressed.filter((p) => p === 'free spin: Spin')).toHaveLength(2);
});

test('a free spin press that sends a new bet stops the run', async ({}, testInfo) => {
  await expect(capture({ url: BASE + '?buy=1&manualFs=3&manualBet=1', outDir: testInfo.outputPath('run'), ...MANUAL }))
    .rejects.toMatchObject({ code: 'SECOND_BET', exitCode: 7 });
});

test('without --manual-spins a bonus that waits for the player ends as STALL and Spin is not pressed', async ({}, testInfo) => {
  const logs = [];
  await expect(capture({ url: BASE + '?buy=1&manualFs=3', outDir: testInfo.outputPath('run'), ...MANUAL, manualSpins: false, log: (l) => logs.push(l) }))
    .rejects.toMatchObject({ code: 'STALL', exitCode: 7 });
  expect(byHand(logs)).toEqual([]);
});

test('after a cut Spin is never pressed by hand: the round may be over and the press would bet', async ({}, testInfo) => {
  const logs = [];
  const out = testInfo.outputPath('run');
  await capture({ url: BASE + '?buy=1&manualFs=3&restoreMs=4000', outDir: out, ...MANUAL, dropAfterSpinMs: 300, log: (l) => logs.push(l) }).catch(() => {});
  expect(byHand(logs)).toEqual([]);
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(1);
});

test('a spin resent after the reconnect stops the run as SECOND_BET', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(capture({ url: BASE + '?resend=1', outDir: out, spins: 1, dropAfterSpinMs: 500, ...FAST }))
    .rejects.toMatchObject({ code: 'SECOND_BET', exitCode: 7 });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('no free spin is pressed after the round has finished', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  // the first Spin is covered, so its click waits 2 s: the round ends in that wait, before the second Spin is tried
  await capture({ url: BASE + '?buy=1&manualFs=2&twoSpins=1&lateFinish=3000', outDir: out, ...MANUAL });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(1);
});

const doubleOf = (out) => JSON.parse(readFileSync(out + '/double.json', 'utf8'));
const DOUBLE = { spins: 0, doubleClick: 'Spin', actionTimeoutMs: 3000, ...FAST };

test('a button that takes both clicks is two bets, exit 12', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(capture({ url: BASE, outDir: out, ...DOUBLE })).rejects.toMatchObject({ code: 'DOUBLE_BET', exitCode: 12 });
  expect(doubleOf(out)).toMatchObject({ button: 'Spin', requests_sent: 2, second_click: 'done' });
  expect(existsSync(out + '/diagnostics.png')).toBe(true);
});

test('a button locked after the first click is one bet, exit 0', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await capture({ url: BASE + '?lockSpin=1', outDir: out, ...DOUBLE });
  expect(doubleOf(out)).toMatchObject({ requests_sent: 1, second_click: 'button gone', balance_before: 100 });
  expect(spinsSent(out + '/frames.jsonl')).toHaveLength(1);
});

test('a button that sends nothing is NO_BET, exit 13', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await expect(capture({ url: BASE + '?deadSpin=1', outDir: out, ...DOUBLE })).rejects.toMatchObject({ code: 'NO_BET', exitCode: 13 });
  expect(doubleOf(out)).toMatchObject({ requests_sent: 0 });
});

test('a button that disappears is not replaced by the one under it', async ({}, testInfo) => {
  const out = testInfo.outputPath('run');
  await capture({ url: BASE + '?swapSpin=1', outDir: out, ...DOUBLE });
  expect(doubleOf(out)).toMatchObject({ requests_sent: 1, second_click: 'button gone' });
});

test('--double with spins is refused', async ({}, testInfo) => {
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, doubleClick: 'Spin', ...FAST }))
    .rejects.toMatchObject({ code: 'BAD_ARG', exitCode: 2 });
});

// A real phone is not part of the tests: the fake hands out an ordinary Chromium the way adb hands out the phone's Chrome.
const fakePhone = (closed) => ({
  devices: async () => [{
    model: () => 'Fake Phone',
    launchBrowser: async () => {
      const browser = await chromium.launch();
      const context = await browser.newContext({ viewport: { width: 390, height: 700 } });
      const close = context.close.bind(context);
      context.close = async () => { await close(); await browser.close(); closed.push('browser'); };
      return context;
    },
    close: async () => closed.push('phone'),
  }],
});

test('--android records a spin in the Chrome of the phone and lets the phone go', async ({}, testInfo) => {
  const closed = [];
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, android: true, androidApi: fakePhone(closed), ...FAST });
  expect(readFrames(result.framesPath).some((f) => isAck(f, 'spin'))).toBe(true);
  expect(result.browser).toBe('android Fake Phone');
  expect(closed).toEqual(['browser', 'phone']);
});

test('--android without a connected phone says so', async ({}, testInfo) => {
  const none = { devices: async () => [] };
  await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), android: true, androidApi: none, ...FAST })).rejects.toMatchObject({ code: 'NO_PHONE' });
});

test('--android takes the phone as it is: no emulation, window size or video', async ({}, testInfo) => {
  for (const extra of [{ device: 'iPhone 13' }, { viewport: '800x600' }, { headed: true }, { video: testInfo.outputPath('v') }, { browserName: 'firefox' }]) {
    await expect(capture({ url: BASE, outDir: testInfo.outputPath('run'), android: true, androidApi: fakePhone([]), ...extra, ...FAST })).rejects.toMatchObject({ code: 'BAD_ARG' });
  }
});


test('--android: a close that fails neither leaves the phone held nor replaces the result of the run', async ({}, testInfo) => {
  const closed = [];
  const phone = fakePhone(closed);
  const api = { devices: async () => {
    const [device] = await phone.devices();
    const launch = device.launchBrowser;
    device.launchBrowser = async () => {
      const context = await launch();
      const close = context.close;
      context.close = async () => { await close(); throw new Error('the phone browser is gone'); };
      return context;
    };
    return [device];
  } };
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, android: true, androidApi: api, ...FAST });
  expect(result.browser).toBe('android Fake Phone');
  expect(closed).toContain('phone');
});

test('--android: a phone that cannot be let go does not replace the result of the run', async ({}, testInfo) => {
  const phone = fakePhone([]);
  const api = { devices: async () => {
    const [device] = await phone.devices();
    device.close = async () => { throw new Error('the cable is out'); };
    return [device];
  } };
  const result = await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 1, android: true, androidApi: api, ...FAST });
  expect(result.browser).toBe('android Fake Phone');
});

// The game of the demo: a screen wide box with hidden overflow and content wider than it (live, Temple of Minotaur on
// an S20: 413 px in 360). A finger cannot scroll it; focus() of the game and the click of the test driver do.
const NUDGE = `<style>body{margin:0}</style><div id="app" style="width:300px;height:600px;overflow:hidden"><div style="width:353px;height:560px">
  <button style="margin-left:280px;width:70px" onclick="document.title = 'pressed'">No</button>
  </div></div>
  <div id="ticker" style="width:100px;height:20px;overflow:hidden"><div style="width:400px">text</div></div>`;
// A game that turns a page by scrolling a whole screen width: wide enough content that the turn is not clamped to a nudge.
const PAGES = `<style>body{margin:0}</style><div id="app" style="width:300px;height:600px;overflow:hidden"><div style="width:900px;height:560px">
  <button onclick="document.getElementById('app').scrollLeft = 300">next</button></div></div>
  <div id="ticker" style="width:100px;height:20px;overflow:hidden"><div style="width:400px">text</div></div>`;
const scrolled = (page, id) => page.evaluate((name) => document.getElementById(name).scrollLeft, id);

test.describe('a screen sized box with hidden overflow', () => {
  test.use({ viewport: { width: 300, height: 600 } });

  test('stays at home around a click, whoever moved it: the driver, the game or a second click in flight', async ({ page }) => {
    await page.setContent(NUDGE);
    await page.getByRole('button', { name: 'No' }).click();
    expect(await scrolled(page, 'app')).toBeGreaterThan(0); // the driver alone moves it
    const said = [];
    await Promise.all([clickInPlace(page.getByRole('button', { name: 'No' }), undefined, (line) => said.push(line)),
      clickInPlace(page.getByRole('button', { name: 'No' }))]);
    expect([await page.title(), await scrolled(page, 'app')]).toEqual(['pressed', 0]);
    expect(said.join()).toContain('put back');
  });

  test('keeps a page the game turns on a click, and a small box the game scrolls itself', async ({ page }) => {
    await page.setContent(PAGES);
    await page.evaluate(() => { document.getElementById('ticker').scrollLeft = 30; });
    await clickInPlace(page.getByRole('button', { name: 'next' }));
    expect([await scrolled(page, 'app'), await scrolled(page, 'ticker')]).toEqual([300, 30]);
  });
});

// The phone's Chrome keeps the tabs a run leaves: twelve slots must not mean twelve tabs more (live, S20: 13 of 18).
test('--android uses the tab the browser opened with and leaves no tab behind', async ({}, testInfo) => {
  const phone = fakePhone([]);
  let left = -1;
  let opened = 0;
  const api = { devices: async () => {
    const [device] = await phone.devices();
    const launch = device.launchBrowser;
    device.launchBrowser = async () => {
      const context = await launch();
      await context.newPage(); // as the real browser starts: one empty tab
      const newPage = context.newPage.bind(context);
      context.newPage = async () => { opened += 1; return newPage(); };
      const close = context.close;
      context.close = async () => { left = context.pages().length; await close(); };
      return context;
    };
    return [device];
  } };
  await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 0, android: true, androidApi: api, ...FAST });
  expect([opened, left]).toEqual([0, 0]);
});


// Seen on the phone: with no spin asked the step of the caller was skipped without a word, and the run looked done.
test('the step of the caller runs on a run without spins too', async ({}, testInfo) => {
  let ran = false;
  await capture({ url: BASE, outDir: testInfo.outputPath('run'), spins: 0, beforeClose: async () => { ran = true; }, ...FAST });
  expect(ran).toBe(true);
});

// Night run 2026-12-25: GLIFO writes the word in capitals; Georgian and Hebrew words were not known at all.
for (const [lang, shown] of [['es', 'JUGAR'], ['ka', 'ითამაშეთ'], ['he', 'לשחק'], ['he', 'שחק'], ['ka', 'თამაში'], ['uk', 'СТАРТ'], ['he', 'להתחיל']]) {
  test(`the start button is pressed as ${lang} writes it: ${shown}`, async ({}, testInfo) => {
    test.setTimeout(90000);
    const result = await capture({ url: BASE + '?gate=1&playWord=' + encodeURIComponent(shown), outDir: testInfo.outputPath('run'), spins: 1, lang, gateTimeoutS: 40, ...FAST });
    expect(result.pressed.some((p) => p === 'Play' || p === 'intro: START')).toBe(true);
    expect(spinsSent(result.framesPath)).toHaveLength(1);
  });
}
