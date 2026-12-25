import { test, expect } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { exitCode, GAME_SIZES, GAME_WINDOWS, gameFrame, gameShots, hitReport, measureSizes, planFor, rotate, screenTurned, SIZES, sizesFor, soundWindow, stillAtStart, textReport, verdicts, watchStops } from '../window_matrix.mjs';

// Who gets the tap: a picture shows two buttons close together, only the page says which one takes the finger.
const at = (left, top, width, height, extra = '') => `style="position:absolute;margin:0;padding:0;border:0;left:${left}px;top:${top}px;width:${width}px;height:${height}px;${extra}"`;

test('a button that takes taps of another one is named with the part it takes', async ({ page }) => {
  await page.setContent(`<button ${at(100, 300, 64, 64, 'border-radius:50%')}>Spin</button><button aria-label="Store" ${at(80, 270, 104, 40)}></button>`);
  const rows = await hitReport(page.mainFrame());
  expect(rows).toHaveLength(1);
  expect(rows[0]).toMatchObject({ button: 'Spin', by: 'Store', to: 10, height: 64 });
  expect(rows[0].from).toBeLessThanOrEqual(2);
  expect(rows[0].share).toBeGreaterThan(3);
});

test('a part of a button outside the frame is reported', async ({ page }) => {
  await page.setContent(`<button ${at(100, -20, 40, 40)}>+</button>`);
  const rows = await hitReport(page.mainFrame());
  expect(rows).toEqual([expect.objectContaining({ button: '+', by: 'outside the frame', from: 0, height: 40 })]);
  expect(rows[0].to).toBeGreaterThanOrEqual(19);
  expect(rows[0].to).toBeLessThanOrEqual(21);
});

test('buttons apart, a see-through layer and a hidden button are not findings', async ({ page }) => {
  await page.setContent(`<button ${at(10, 10, 60, 60)}><span>Spin</span></button><button ${at(100, 10, 60, 60)}>Store</button>
    <div ${at(0, 0, 300, 300, 'pointer-events:none')}></div><button ${at(10, 10, 60, 60, 'visibility:hidden')}>Ghost</button><button ${at(10, 100, 60, 60, 'pointer-events:none')}>Off</button>
    <button ${at(10, -20, 40, 6)}></button>`); // a 6px grip of a closed drawer is nothing a finger aims at
  expect(await hitReport(page.mainFrame())).toEqual([]);
});

// The site goes to full screen when the game starts: a window in full screen cannot be resized, and the sizes are
// those of a browser with its bars anyway.
test('full screen is left before the window is resized', async ({ page }, testInfo) => {
  await page.setContent('<button onclick="document.documentElement.requestFullscreen()">full</button>');
  await page.locator('button').click();
  await expect.poll(() => page.evaluate(() => Boolean(document.fullscreenElement))).toBe(true);
  const files = await gameShots(page, [['narrow', 320, 568]], testInfo.outputDir, 0);
  expect(files).toHaveLength(1);
  expect(await page.evaluate(() => [Boolean(document.fullscreenElement), window.innerWidth])).toEqual([false, 320]);
});

// A real phone cannot be resized, and every picture of a size is followed by the caller's own check.
test('a phone is pictured as it is and the check runs after each picture', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 300, height: 600 });
  await page.setContent('<p>game</p>');
  const checked = [];
  const files = await gameShots(page, [['android_portrait', null, null]], testInfo.outputDir, 0, () => {}, async (size) => checked.push(size));
  expect([readFileSync(files[0]).readUInt32BE(16), readFileSync(files[0]).readUInt32BE(20)]).toEqual([300, 600]);
  expect(checked).toEqual(['android_portrait']);
});

// The game itself at many screen sizes: overlapping buttons show only there, the sound window has none.
test('the game is pictured once at every size, in that size', async ({ page }, testInfo) => {
  await page.setContent('<p>game</p>');
  const files = await gameShots(page, [['small', 320, 568], ['low', 844, 390]], testInfo.outputDir, 0);
  expect(files.map((f) => [path.basename(f), readFileSync(f).readUInt32BE(16), readFileSync(f).readUInt32BE(20)]))
    .toEqual([['game_small.png', 320, 568], ['game_low.png', 844, 390]]);
});

// F02: the queue of all slots must stop on the first refusal, whenever it comes; an asset 403 is not one.
test('a 429 or a 403 that is not an asset is remembered, whenever it comes', async ({ page }) => {
  await page.route('**/*', (route) => {
    const url = route.request().url();
    const status = url.includes('limited') ? 429 : url.includes('config') || url.endsWith('.avif') ? 403 : 200;
    return route.fulfill({ status, contentType: 'text/html', body: '<p>x</p>' });
  });
  const stopped = watchStops(page);
  await page.goto('http://matrix.test/');
  await page.evaluate(() => fetch('/assets/a.avif'));
  expect(stopped()).toBeNull();
  await page.evaluate(() => fetch('/config'));
  expect(stopped()).toBe('HTTP 403 on a request that is not an asset');
  await page.evaluate(() => fetch('/limited'));
  expect(stopped()).toBe('HTTP 403 on a request that is not an asset'); // the first one is kept
});

test('a 429 alone stops too', async ({ page }) => {
  await page.route('**/*', (route) => route.fulfill({ status: 429, body: '' }));
  const stopped = watchStops(page);
  await page.goto('http://matrix.test/').catch(() => {});
  expect(stopped()).toBe('HTTP 429 from the demo');
});

test('a button below the page is off screen even when its own frame still holds it', async ({ page }) => {
  await page.setContent('<iframe style="width:300px;height:900px;border:0" srcdoc="<button style=\'position:absolute;top:800px\'>No</button>"></iframe>');
  const frame = () => page.frames()[1];
  await frame().waitForSelector('button');
  const rows = await measureSizes(page, frame, [['low', 390, 600], ['tall', 390, 1000]], /^no$/i, 0);
  expect(rows.map((r) => [r.size, r.onScreen])).toEqual([['low', false], ['tall', true]]);
});

test('the game frame is waited for, and its absence is said', async ({ page }) => {
  await page.setContent('<p>no game</p>');
  await expect(gameFrame(page, 'cloudfront.net', 500)).rejects.toThrow('no game frame');
  await page.evaluate(() => setTimeout(() => document.body.insertAdjacentHTML('beforeend', '<iframe src="about:blank#cloudfront.net"></iframe>'), 300));
  expect((await gameFrame(page, 'cloudfront.net', 5000)).url()).toContain('cloudfront.net');
});

// A start window like the game's: fixed, no scroll, 496px of content with the buttons at the bottom (BUG-07).
const WINDOW = `<div style="position:fixed;inset:0;display:flex;flex-direction:column;align-items:center">
  <div style="height:440px;flex:none"></div><button style="height:48px;flex:none">No</button><button style="height:48px;flex:none;position:absolute;top:440px;left:0">Yes</button></div>
  <button style="display:none">No</button>`;

test('a button below the fold is off screen at that size and on screen at a taller one', async ({ page }) => {
  await page.setContent(WINDOW);
  const rows = await measureSizes(page, () => page.mainFrame(), [['tall', 390, 844], ['low', 844, 390]], /^(no|yes)$/i, 0);
  expect(rows.map((r) => [r.size, r.button, r.onScreen])).toEqual([
    ['tall', 'No', true], ['tall', 'Yes', true], ['low', 'No', false], ['low', 'Yes', false],
  ]);
  expect(rows[2]).toMatchObject({ frame: '844x390', top: 440, bottom: 488 });
});

test('a size where the button is not drawn at all is reported, not skipped', async ({ page }) => {
  await page.setContent('<p>no buttons here</p>');
  const rows = await measureSizes(page, () => page.mainFrame(), [['low', 844, 390]], /^no$/i, 0);
  expect(rows).toEqual([{ size: 'low', frame: '844x390', button: '(none found)', top: null, bottom: null, onScreen: false }]);
});

test('one line per size says whether every button can be pressed', () => {
  const row = (size, button, onScreen) => ({ size, frame: 'x', button, top: 0, bottom: 1, onScreen });
  expect(verdicts([row('a', 'No', true), row('a', 'Yes', true), row('b', 'No', false), row('b', 'Yes', true)]))
    .toEqual([['a', 'x', 'ok'], ['b', 'x', 'off screen: No']]);
});

test('a button that disappears at one size is not called ok', () => {
  const row = (size, button, onScreen) => ({ size, frame: 'x', button, top: 0, bottom: 1, onScreen });
  expect(verdicts([row('a', 'No', true), row('a', 'Yes', true), row('b', 'Yes', true)]))
    .toEqual([['a', 'x', 'ok'], ['b', 'x', 'off screen: No (not drawn)']]);
});

test('the list of sizes covers phones both ways, a tablet and desktops', () => {
  const names = SIZES.map(([name]) => name);
  for (const need of ['phone_small_portrait', 'phone_small_landscape', 'phone_portrait', 'phone_landscape', 'tablet_portrait', 'desktop_short', 'desktop_1920']) {
    expect(names).toContain(need);
  }
});

// A game lays itself out by the shape of the screen: a gap in full screen can be a button over a button with the
// browser bars (Joker Coin, 2026-12-25). Every common shape, both ways, plus the heights real browsers leave.
test('the game sizes hold every screen shape upright and sideways', () => {
  const sizes = [...GAME_SIZES, ...GAME_WINDOWS];
  const has = (ratio, sideways) => sizes.some(([, width, height]) =>
    (width > height) === sideways && Math.abs(Math.max(width, height) / Math.min(width, height) - ratio) < 0.02);
  for (const [name, ratio] of [['4:3', 4 / 3], ['3:2', 3 / 2], ['16:10', 16 / 10], ['16:9', 16 / 9], ['19.5:9', 19.5 / 9], ['20:9', 20 / 9], ['21:9', 21 / 9]]) {
    expect(has(ratio, false), `${name} upright`).toBe(true);
    expect(has(ratio, true), `${name} sideways`).toBe(true);
  }
  const phones = GAME_SIZES.map(([, width, height]) => `${width}x${height}`);
  // S20 Chrome, iPhone 14 Safari, iPhone SE Safari, a small Android, a folded and an opened foldable
  for (const real of ['360x703', '390x664', '375x548', '360x560', '344x882', '673x841', '841x673']) expect(phones).toContain(real);
  expect(new Set(sizes.map(([name]) => name)).size).toBe(sizes.length);
});

// One run may be only one shape: 16x10 sideways, 10x16 upright, 360x703 that very window.
test('a run can be limited to shapes or exact sizes', () => {
  const sizes = [['a', 1280, 800], ['b', 800, 1280], ['c', 360, 640], ['d', 640, 360]];
  const names = (spec) => sizesFor(spec, sizes).map(([name]) => name);
  expect(names(null)).toEqual(['a', 'b', 'c', 'd']);
  expect(names('16x10')).toEqual(['a']);
  expect(names('10:16')).toEqual(['b']);
  expect(names('16x9,9x16')).toEqual(['d', 'c']);
  expect(sizesFor('360x640,360x703', sizes)).toEqual([['c', 360, 640], ['custom_360x703', 360, 703]]);
  expect(names('16x10,16x10')).toEqual(['a']);
  expect(() => sizesFor('4x3', sizes)).toThrow('no size of shape 4x3');
  expect(() => sizesFor('wide', sizes)).toThrow('a shape is');
});

// The finding is drawn on the picture later: its box comes in the coordinates of the page.
test('a finding says where it is', async ({ page }) => {
  await page.setContent(`<button ${at(100, 300, 64, 64, 'border-radius:50%')}>Spin</button><button ${at(80, 270, 104, 40)}>Store</button>
    <p style="position:absolute;left:10px;top:10px;margin:0">Win {amount}</p>`);
  const [hit] = await hitReport(page.mainFrame());
  expect([hit.x, hit.y, hit.w, hit.h]).toEqual([100, 300, 64, 64]);
  const [text] = await textReport(page.mainFrame());
  expect([text.x, text.y]).toEqual([10, 10]);
  expect(text.w).toBeGreaterThan(40);
});

// A phone turned sideways in its browser leaves far less than its screen: the address bar and the site header stay.
test('the game is also checked at the height a phone has sideways with the browser bars', () => {
  expect(GAME_SIZES).toContainEqual(['phone_800x265', 800, 265]);
});

test('a phone is measured as that phone: its profile, one size, always pictured', () => {
  const plan = planFor('iPhone 13 landscape');
  expect(plan.context.isMobile).toBe(true);
  expect(plan.sizes).toEqual([['iphone_13_landscape', plan.context.viewport.width, plan.context.viewport.height]]);
  expect(plan.pictureAll).toBe(true);
  expect(planFor(null)).toEqual({ context: { viewport: { width: 1280, height: 900 } }, sizes: SIZES, pictureAll: false });
  expect(() => planFor('Nokia 3310 sideways')).toThrow(/unknown device/);
});

test('a size with a button off screen ends the run with a finding, not with 0', async () => {
  const row = (onScreen, button = 'No') => ({ size: 'a', frame: 'x', button, onScreen });
  expect(exitCode([row(true)])).toBe(0);
  expect(exitCode([row(false)])).toBe(1);
  expect(exitCode([row(false, '(none found)')])).toBe(1);
  expect(exitCode([])).toBe(1);
});

// A real phone cannot be resized: the matrix measures the screen it has, turned by adb.
test('without a size the screen is measured as it is', async ({ page }) => {
  await page.setViewportSize({ width: 844, height: 390 });
  await page.setContent(WINDOW);
  const rows = await measureSizes(page, () => page.mainFrame(), [['android_landscape', null, null]], /^(no|yes)$/i, 0);
  expect(page.viewportSize()).toEqual({ width: 844, height: 390 });
  expect(rows.map((r) => [r.button, r.frame, r.onScreen])).toEqual([['No', '844x390', false], ['Yes', '844x390', false]]);
});

test('turning the phone says what it changed and puts it back', async () => {
  const sent = [];
  const answers = { accelerometer_rotation: '1', user_rotation: '0' };
  const device = { shell: async (command) => { sent.push(command); return Buffer.from(answers[command.split(' ').at(-1)] ?? ''); } };
  const restore = await rotate(device, 'landscape');
  expect(sent).toContain('settings put system accelerometer_rotation 0');
  expect(sent).toContain('settings put system user_rotation 1');
  sent.length = 0;
  await restore();
  expect(sent).toEqual(['settings put system user_rotation 0', 'settings put system accelerometer_rotation 1']);
});


// Three "sideways" runs of 2026-12-25 were measured upright: the setting was sent and the screen had not turned yet.
test('a screen that did not turn is an error, not a result', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 700 });
  await expect(screenTurned(page, 'landscape', 300)).rejects.toThrow('the screen did not turn to landscape');
  await expect(screenTurned(page, 'portrait', 300)).resolves.toBeUndefined();
  setTimeout(() => page.setViewportSize({ width: 700, height: 300 }), 300);
  await expect(screenTurned(page, 'landscape', 5000)).resolves.toBeUndefined();
});

test('a failing turn puts the settings back, and a setting that was not there is deleted again', async () => {
  const sent = [];
  const device = { shell: async (command) => {
    sent.push(command);
    if (command === 'settings put system user_rotation 1') throw new Error('adb: device offline');
    return Buffer.from(command.startsWith('settings get') ? (command.endsWith('user_rotation') ? 'null' : '1') : '');
  } };
  await expect(rotate(device, 'landscape')).rejects.toThrow('device offline');
  expect(sent).toContain('settings delete system user_rotation');
  expect(sent).toContain('settings put system accelerometer_rotation 1');
});

// A night queue asks phones and desktops for the same shapes: an upright phone shape has no desktop size, and that is not
// a failure. A shape that neither has stays an error.
test('a shape only the other kind of screen has ends the run well, without a browser', async ({}, testInfo) => {
  const tool = fileURLToPath(new URL('../window_matrix.mjs', import.meta.url));
  const run = (shapes) => spawnSync('node', [tool, '--page-url', 'http://127.0.0.1:1/', '--out', testInfo.outputPath('m'), '--game', '--shapes', shapes], { encoding: 'utf8', timeout: 20000 });
  const upright = run('9x16');
  expect([upright.status, upright.stdout.trim()]).toEqual([0, 'no desktop size of shape 9x16']);
  expect(run('7x1').status).toBe(2);
});

test('--android=landscape is refused and never becomes a run on the computer', async ({}, testInfo) => {
  const tool = fileURLToPath(new URL('../window_matrix.mjs', import.meta.url));
  const run = spawnSync('node', [tool, '--page-url', 'http://127.0.0.1:1/', '--out', testInfo.outputPath('m'), '--android=landscape'], { encoding: 'utf8' });
  expect(run.status).toBe(2);
  expect(run.stderr).toContain('--android needs portrait or landscape');
});

// A 429 while the game loads must stop the queue (exit 5), not read as a game that took too long.
test('a stop during the wait for the sound window is said as a stop, a slow game as an error', async ({ page }) => {
  await page.setContent('<p>loading</p>');
  expect(await soundWindow(page, () => true, 300)).toBe(false);
  await expect(soundWindow(page, () => false, 300)).rejects.toThrow();
  await page.setContent('<button>No</button>');
  expect(await soundWindow(page, () => false, 300)).toBe(true);
});

test('a game that never left its start window is told from a started one', async ({ page }) => {
  await page.setContent('<button>Yes</button><button>No</button>');
  expect(await stillAtStart(page)).toBe(true);
  await page.setContent('<button>Spin</button><button style="display:none">No</button>');
  expect(await stillAtStart(page)).toBe(false);
});
