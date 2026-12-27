import { expect, test } from '@playwright/test';
import { caption, tapAndShow, verdict } from '../tap_video.mjs';

test('on a phone the tap is a touch and not a mouse click', async ({ browser }) => {
  const context = await browser.newContext({ hasTouch: true, viewport: { width: 320, height: 568 } });
  const page = await context.newPage();
  await page.setContent(`<button style="position:fixed;left:10px;top:200px;width:80px;height:80px">Spin</button>
    <script>window.touches = []; document.querySelector('button').addEventListener('pointerdown', (e) => window.touches.push(e.pointerType));</script>`);
  await tapAndShow(page, { x: 50, y: 240 }, { settleMs: 0, touch: true });
  expect(await page.evaluate(() => window.touches)).toEqual(['touch']);
  await context.close();
});

test('each video is accepted only when the wrong thing really happened', () => {
  const tap = { was: 'off', now: 'on', store: false };
  expect(verdict('20', [tap, tap, { ...tap, store: true }], 0)).toBe(true);
  expect(verdict('20', [tap, tap, { ...tap, store: true }], 1)).toBe(false);
  expect(verdict('16', [{ store: true, bets: 1 }, { store: false, bets: 2 }], 2)).toBe(true);
  expect(verdict('16', [{ store: false, bets: 2 }, { store: false, bets: 3 }], 3)).toBe(false);
  expect(verdict('16', [], 1)).toBe(false);
});

test('the tap is drawn where it happened and still reaches the button under it', async ({ page }) => {
  await page.setContent(`<button style="position:fixed;left:100px;top:100px;width:80px;height:80px">Spin</button>
    <script>window.hits = 0; document.querySelector('button').onclick = () => window.hits++;</script>`);
  await tapAndShow(page, { x: 120, y: 140 }, { settleMs: 0 });
  const ring = await page.locator('[data-tap]').boundingBox();
  expect(Math.abs(ring.x + ring.width / 2 - 120)).toBeLessThan(40);
  expect(Math.abs(ring.y + ring.height / 2 - 140)).toBeLessThan(40);
  expect(await page.evaluate(() => window.hits)).toBe(1);
});

test('the caption says one thing at a time and never takes a click', async ({ page }) => {
  await page.setContent('<p>game</p>');
  await caption(page, 'перший крок');
  await caption(page, 'другий крок');
  await expect(page.locator('[data-caption]')).toHaveText('другий крок');
  await expect(page.locator('[data-caption]')).toHaveCSS('pointer-events', 'none');
});

test('the ring is gone soon after the tap, so it does not seem to press what opened under it', async ({ page }) => {
  await page.setContent('<p>game</p>');
  await tapAndShow(page, { x: 50, y: 50 }, { settleMs: 1600, leadMs: 0 });
  await expect(page.locator('[data-tap]')).toHaveCount(0, { timeout: 100 });
});
