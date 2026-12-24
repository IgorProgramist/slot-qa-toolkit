// Are the buttons of a game window on screen at every phone, tablet and desktop size? One load per slot: the window is
// opened once and only the size of the browser changes (no phone emulation: the defect it looks for is layout, BUG-07).
//
//   node TOOLS/ws_capture/window_matrix.mjs --page-url https://atata.games/games/<slot>/play --out <dir>
//   ... --device "iPhone 13 landscape"   that phone alone (Chromium emulation), its picture always saved
//
// Stops before the sound window is answered, so nothing is bet. Writes matrix.csv and a picture of each failing size.
// A 429 or a 403 that is not an asset, whenever it comes, ends the run with exit 5 (the queue stops on it).
import { chromium, devices } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { isStaticAsset } from './capture.mjs';

export const SIZES = [
  ['phone_small_portrait', 375, 667],
  ['phone_small_landscape', 667, 375],
  ['phone_portrait', 390, 844],
  ['phone_landscape', 844, 390],
  ['phone_large_portrait', 430, 932],
  ['phone_large_landscape', 932, 430],
  ['tablet_portrait', 768, 1024],
  ['tablet_landscape', 1024, 768],
  ['desktop_short', 1280, 480],
  ['desktop_768', 1366, 768],
  ['desktop_1920', 1920, 1080],
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** What to open and measure: every size on a desktop profile, or one emulated phone that is always pictured. */
export function planFor(device) {
  if (!device) return { context: { viewport: { width: 1280, height: 900 } }, sizes: SIZES, pictureAll: false };
  if (!devices[device]) throw new Error(`unknown device ${device}`);
  const context = devices[device];
  const { width, height } = context.viewport;
  return { context, sizes: [[device.toLowerCase().replace(/\W+/g, '_'), width, height]], pictureAll: true };
}

/** The first refusal of the demo, kept whenever it comes: a 429, or a 403 that is not an asset. */
export function watchStops(page) {
  let stop = null;
  page.on('response', (response) => {
    if (stop) return;
    const status = response.status();
    if (status === 429) stop = 'HTTP 429 from the demo';
    else if (status === 403 && !isStaticAsset(response, new URL(response.url()).pathname)) stop = 'HTTP 403 on a request that is not an asset';
  });
  return () => stop;
}

/** The frame of the game client, waited for. */
export async function gameFrame(page, host, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const frame = page.frames().find((f) => f.url().includes(host));
    if (frame) return frame;
    if (Date.now() > deadline) throw new Error(`no game frame of ${host}`);
    await sleep(200);
  }
}

/** One row per size and matching button of the frame `frameOf(page)`; a size without any says so. On screen means inside
 * its own frame and inside the page: a frame taller than the window hides its buttons too. */
export async function measureSizes(page, frameOf, sizes, names, settleMs = 1500) {
  const rows = [];
  for (const [size, width, height] of sizes) {
    await page.setViewportSize({ width, height });
    await sleep(settleMs);
    const frame = frameOf(page);
    const inside = await frame.evaluate(() => `${window.innerWidth}x${window.innerHeight}`);
    const buttons = [];
    for (const handle of await frame.$$('button')) {
      const own = await handle.evaluate((b, [source, flags]) => {
        if (!new RegExp(source, flags).test(b.textContent.trim()) || !b.getClientRects().length) return null;
        const r = b.getBoundingClientRect();
        return { button: b.textContent.trim(), inFrame: r.top >= 0 && r.left >= 0 && r.bottom <= window.innerHeight && r.right <= window.innerWidth };
      }, [names.source, names.flags]);
      const box = own && (await handle.boundingBox());
      if (!box) continue;
      const onPage = box.x >= 0 && box.y >= 0 && box.x + box.width <= width + 0.5 && box.y + box.height <= height + 0.5;
      buttons.push({ button: own.button, top: Math.round(box.y), bottom: Math.round(box.y + box.height), onScreen: own.inFrame && onPage });
    }
    const found = buttons.length ? buttons : [{ button: '(none found)', top: null, bottom: null, onScreen: false }];
    rows.push(...found.map((b) => ({ size, frame: inside, ...b })));
  }
  return rows;
}

/** One picture of the matrix; a refused one is said, the rows are already measured and written. */
export async function picture(page, file, say = console.log) {
  try {
    await page.screenshot({ path: file, scale: 'css' });
    return true;
  } catch (error) {
    say(`screenshot not taken: ${path.basename(file)}: ${error.message.split('\n')[0]}`);
    return false;
  }
}

/** [size, frame, "ok" | "off screen: names"] per size, in the order measured. */
export function verdicts(rows) {
  const names = [...new Set(rows.map((row) => row.button))].filter((name) => name !== '(none found)');
  const bySize = new Map();
  for (const row of rows) {
    const entry = bySize.get(row.size) ?? { frame: row.frame, off: [], drawn: new Set() };
    entry.drawn.add(row.button);
    if (!row.onScreen) entry.off.push(row.button);
    bySize.set(row.size, entry);
  }
  return [...bySize].map(([size, { frame, off, drawn }]) => {
    // A button drawn at another size and not at this one cannot be pressed here either.
    if (!drawn.has('(none found)')) off.push(...names.filter((name) => !drawn.has(name)).map((name) => `${name} (not drawn)`));
    return [size, frame, off.length ? `off screen: ${off.join(', ')}` : 'ok'];
  });
}

/** 0 only when every size was measured and every button was on screen. */
export function exitCode(rows) {
  return rows.length && verdicts(rows).every(([, , verdict]) => verdict === 'ok') && rows.every((row) => row.onScreen) ? 0 : 1;
}

export async function press(locator, timeout, stopped = () => null) {
  if (stopped()) return false; // a 429 or 403 ends the clicking at once
  try {
    await locator.click({ timeout });
    await sleep(2000);
    return true;
  } catch {
    return false;
  }
}

async function main(argv) {
  const value = (flag) => argv[argv.indexOf(flag) + 1];
  if (!argv.includes('--page-url') || !argv.includes('--out')) {
    console.error('usage: window_matrix.mjs --page-url <slot page> --out <dir> [--device "iPhone 13 landscape"]');
    return 2;
  }
  // Without a name the desktop matrix ran in silence and the asked phone was never measured.
  const device = argv.findIndex((a) => a === '--device' || a.startsWith('--device='));
  if (device >= 0 && (argv[device] !== '--device' || !argv[device + 1] || argv[device + 1].startsWith('--'))) {
    console.error('--device needs a name after a space: --device "iPhone 13 landscape"');
    return 2;
  }
  const out = value('--out');
  const plan = planFor(argv.includes('--device') ? value('--device') : null);
  mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ args: process.platform === 'win32' ? ['--enable-gpu', '--use-angle=d3d11', '--ignore-gpu-blocklist'] : [] });
  try {
    const page = await (await browser.newContext(plan.context)).newPage();
    const stopped = watchStops(page);
    const refused = () => {
      const stop = stopped();
      if (stop) console.error(`capture failed (exit 5): ${stop}, stopped`);
      return Boolean(stop);
    };
    await page.goto(value('--page-url'));
    await press(page.getByRole('region', { name: /cookie/i }).getByRole('button', { name: /^reject$/i }), 15000, stopped);
    await press(page.getByRole('dialog').getByRole('button', { name: /\b18\b/ }), 15000, stopped);
    await press(page.getByRole('button', { name: /^en\b/i }).first(), 15000, stopped);
    await press(page.getByRole('button', { name: /^apply$/i }), 8000, stopped);
    const game = page.frameLocator("iframe[src*='spingogames.com']").frameLocator("iframe[src*='cloudfront.net']");
    console.log('waiting for the sound window (up to 90 s)');
    await game.getByRole('button', { name: /^no$/i }).first().waitFor({ timeout: 90000 });
    await sleep(3000);
    if (refused()) return 5;
    const frame = await gameFrame(page, 'cloudfront.net');
    const frameOf = () => frame;
    const rows = await measureSizes(page, frameOf, plan.sizes, /^(no|yes)$/i);
    writeFileSync(path.join(out, 'matrix.csv'), ['size,frame,button,top,bottom,on_screen',
      ...rows.map((r) => [r.size, r.frame, r.button, r.top ?? '', r.bottom ?? '', r.onScreen].join(','))].join('\n') + '\n');
    for (const [size, frame, verdict] of verdicts(rows)) {
      console.log(`${size} (${frame}): ${verdict}`);
      if (verdict === 'ok' && !plan.pictureAll) continue;
      const [, width, height] = plan.sizes.find(([name]) => name === size);
      await page.setViewportSize({ width, height });
      await sleep(1500);
      await picture(page, path.join(out, `${size}.png`));
    }
    return refused() ? 5 : exitCode(rows);
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2)).catch((error) => {
    console.error(String(error.message).split('\n')[0]);
    return 1;
  });
}
