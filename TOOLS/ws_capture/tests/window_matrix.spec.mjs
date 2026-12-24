import { test, expect } from '@playwright/test';
import { exitCode, gameFrame, measureSizes, planFor, SIZES, verdicts, watchStops } from '../window_matrix.mjs';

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

