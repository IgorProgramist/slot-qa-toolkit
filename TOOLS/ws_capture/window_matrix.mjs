// Are the buttons of a game window on screen at every phone, tablet and desktop size? One load per slot: the window is
// opened once and only the size of the browser changes (no phone emulation: the defect it looks for is layout, BUG-07).
//
//   node TOOLS/ws_capture/window_matrix.mjs --page-url https://atata.games/games/<slot>/play --out <dir>
//   ... --device "iPhone 13 landscape"   that phone alone (Chromium emulation), its picture always saved
//   ... --game [--shapes 16x10,360x703]   answers the sound window (no bet), pictures the GAME at every GAME_SIZES size
//                                         and writes hits.csv (which button takes the taps of which) and text_issues.csv
//                                         (cut, off screen or unfilled texts); --phone for the phone and tablet shapes
//   ... --android landscape              a real phone over adb, turned that way; its rotation settings are put back
//
// Stops before the sound window is answered, so nothing is bet. Writes matrix.csv and a picture of each failing size.
// A 429 or a 403 that is not an asset, whenever it comes, ends the run with exit 5 (the queue stops on it).
import { chromium, devices } from '@playwright/test';
import { _android } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { clickInPlace, isStaticAsset } from './capture.mjs';
import { closeTestTabs } from './lib/phone_tabs.mjs';

export const SIZES = [
  ['phone_small_portrait', 375, 667],
  ['phone_small_landscape', 667, 375],
  ['phone_portrait', 390, 844],
  ['phone_landscape', 844, 390],
  ['phone_large_portrait', 430, 932],
  ['phone_large_landscape', 932, 430],
  ['phone_812x375', 812, 375],
  ['tablet_portrait', 768, 1024],
  ['tablet_landscape', 1024, 768],
  ['desktop_short', 1280, 480],
  ['desktop_768', 1366, 768],
  ['desktop_1920', 1920, 1080],
];

// Screens where controls can run into each other. The game lays itself out by the shape, so every common shape is here
// upright and sideways, and the heights that are left when the browser bars stay on screen.
const touch = (width, height) => [`phone_${width}x${height}`, width, height];
export const GAME_SIZES = [
  // full screen: 16:9 (small), 16:9, 19.5:9, 20:9, 21:9
  touch(320, 568), touch(360, 640), touch(390, 844), touch(360, 800), touch(360, 840),
  // with browser bars: S20 Chrome, iPhone 14 Safari, iPhone SE Safari, a small Android, a Pixel 7
  touch(360, 703), touch(390, 664), touch(375, 548), touch(360, 560), touch(412, 915), touch(430, 932),
  // foldable closed and open; 3:2, 4:3 and 16:10 tablets
  touch(344, 882), touch(673, 841), touch(640, 960), touch(768, 1024), touch(800, 1280),
  // sideways: full screen shapes, then with the browser bars
  touch(640, 360), touch(844, 390), touch(800, 360), touch(840, 360), touch(960, 640), touch(1024, 768), touch(1280, 800),
  touch(841, 673), touch(667, 375), touch(844, 340), touch(800, 265),
];
const mouse = (width, height) => [`desktop_${width}x${height}`, width, height];
export const GAME_WINDOWS = [
  mouse(1280, 720), mouse(1280, 800), mouse(1024, 768), mouse(1366, 768), mouse(1920, 1080), mouse(2560, 1080), mouse(1280, 480),
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** The sizes of one run: "16x10" is that shape sideways and "10x16" upright, "360x703" that very window; comma
 * separated. No spec keeps them all. */
export function sizesFor(spec, sizes) {
  if (!spec) return sizes;
  const picked = new Map();
  for (const one of spec.split(',')) {
    const parts = /^(\d+)[x:](\d+)$/.exec(one.trim());
    if (!parts) throw new Error(`a shape is 16x10 or 360x703, got ${one}`);
    const [width, height] = [Number(parts[1]), Number(parts[2])];
    let found;
    if (Math.min(width, height) >= 100) {
      found = [sizes.find(([, w, h]) => w === width && h === height) ?? [`custom_${width}x${height}`, width, height]];
    } else {
      found = sizes.filter(([, w, h]) => (w > h) === (width > height)
        && Math.abs(Math.max(w, h) / Math.min(w, h) - Math.max(width, height) / Math.min(width, height)) < 0.02);
      if (!found.length) throw new Error(`no size of shape ${one}`);
    }
    for (const size of found) picked.set(size[0], size);
  }
  return [...picked.values()];
}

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

/** Turn a real phone (portrait | landscape) and return the function that puts its two rotation settings back. */
export async function rotate(device, orientation) {
  const read = async (name) => String(await device.shell(`settings get system ${name}`)).trim();
  const before = { user_rotation: await read('user_rotation'), accelerometer_rotation: await read('accelerometer_rotation') };
  // Every setting is tried on its own: one refused command must not leave the other one changed.
  const restore = async () => {
    const failed = [];
    for (const [name, value] of Object.entries(before)) {
      await device.shell(value === 'null' ? `settings delete system ${name}` : `settings put system ${name} ${value}`)
        .catch((error) => failed.push(error.message));
    }
    if (failed.length) throw new Error(`rotation settings not put back: ${failed.join('; ')}`);
  };
  try {
    await device.shell('settings put system accelerometer_rotation 0');
    await device.shell(`settings put system user_rotation ${orientation === 'landscape' ? 1 : 0}`);
  } catch (error) {
    await restore().catch(() => {});
    throw error;
  }
  return restore;
}

/** Wait until the page has the shape the phone was turned to: the setting is sent before the screen follows. */
export async function screenTurned(page, orientation, timeoutMs = 8000) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const sideways = await page.evaluate(() => window.innerWidth > window.innerHeight);
    if (sideways === (orientation === 'landscape')) return;
    if (Date.now() > deadline) throw new Error(`the screen did not turn to ${orientation}`);
    await sleep(200);
  }
}

/** One row per size and matching button of the frame `frameOf(page)`; a size without any says so. On screen means inside
 * its own frame and inside the page: a frame taller than the window hides its buttons too. */
export async function measureSizes(page, frameOf, sizes, names, settleMs = 1500) {
  const rows = [];
  for (let [size, width, height] of sizes) {
    if (width) await page.setViewportSize({ width, height });
    await sleep(settleMs);
    // A real phone keeps its own size: measured as it stands.
    if (!width) ({ width, height } = await page.evaluate(() => ({ width: window.innerWidth, height: window.innerHeight })));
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

/** Who gets the tap: every visible button is sampled over its own shape and the frame is asked what lies on top. One row
 * per (button, taker): the share of its points that are not its own and the lines they span, in CSS px from its top.
 * The taker is another button or "outside the frame"; a layer that is no button is not judged. */
export async function hitReport(frame) {
  return frame.evaluate(() => {
    const controls = 'button, [role="button"]';
    const nameOf = (el) => (el.getAttribute('aria-label') || el.textContent.trim() || el.querySelector('img[alt]')?.alt || el.className || el.tagName)
      .toString().replace(/\s+/g, ' ').slice(0, 40);
    const rows = [];
    for (const control of document.querySelectorAll(controls)) {
      const style = getComputedStyle(control);
      const box = control.getBoundingClientRect();
      if (box.width < 10 || box.height < 10 || style.visibility === 'hidden' || style.pointerEvents === 'none' || style.opacity === '0') continue;
      const [a, b] = [box.width / 2, box.height / 2];
      const step = Math.max(1, Math.min(box.width, box.height) / 100);
      const takers = new Map();
      let points = 0;
      for (let y = box.top + 0.5; y < box.bottom; y += step) {
        for (let x = box.left + 0.5; x < box.right; x += step) {
          if (((x - box.left - box.width / 2) / a) ** 2 + ((y - box.top - box.height / 2) / b) ** 2 > 1) continue;
          points += 1;
          let by = 'outside the frame';
          if (x >= 0 && y >= 0 && x < window.innerWidth && y < window.innerHeight) {
            const top = document.elementFromPoint(x, y);
            if (!top || control.contains(top)) continue;
            const other = top.closest(controls);
            if (!other || other.contains(control)) continue;
            by = nameOf(other);
          }
          const taken = takers.get(by) ?? { count: 0, from: y - box.top, to: 0 };
          taken.count += 1;
          taken.to = y - box.top;
          takers.set(by, taken);
        }
      }
      for (const [by, taken] of takers) {
        rows.push({ button: nameOf(control), by, share: Math.round((100 * taken.count) / points), from: Math.floor(taken.from),
          to: Math.ceil(taken.to), height: Math.round(box.height), x: Math.round(box.left), y: Math.round(box.top),
          w: Math.round(box.width), h: Math.round(box.height) });
      }
    }
    return rows;
  });
}

/** What a player sees of every visible text, in any language: [{kind, text}] where kind is "cut off" (a box hides a
 * part of it), "off screen" (sideways) or "not filled in" ({name} or a raw key). A scrolled box is not a cut. */
export async function textReport(frame) {
  return frame.evaluate(() => {
    const rows = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = node.textContent.trim().replace(/\s+/g, ' ');
      const element = node.parentElement;
      if (!text || ['SCRIPT', 'STYLE'].includes(element.tagName)) continue;
      if (!element.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const own = range.getBoundingClientRect();
      if (!own.width) continue;
      // A 1 px box is how a text is hidden from the eye and left for screen readers.
      if ([element, element.parentElement].some((box) => box && box.clientWidth > 0 && box.clientWidth <= 2 && box.clientHeight <= 2)) continue;
      let kind = null;
      for (let box = element; box && box !== document.body; box = box.parentElement) {
        const style = getComputedStyle(box);
        if (/auto|scroll/.test(style.overflowX + style.overflowY)) break;
        const around = box.getBoundingClientRect();
        const sideways = /hidden|clip/.test(style.overflowX) && box.scrollWidth > box.clientWidth + 1
          && (style.textOverflow === 'ellipsis' || own.right > around.right + 1 || own.left < around.left - 1);
        const below = /hidden|clip/.test(style.overflowY) && box.scrollHeight > box.clientHeight + 2 && own.bottom > around.bottom + 2;
        if (sideways || below) { kind = 'cut off'; break; }
      }
      if (!kind && (own.right > window.innerWidth + 1 || own.left < -1)) kind = 'off screen';
      if (!kind && /\{[\w.]+\}|\b[A-Z]{2,}(_[A-Z0-9]+)+\b/.test(text)) kind = 'not filled in';
      if (kind) rows.push({ kind, text: text.slice(0, 80), x: Math.round(own.left), y: Math.round(own.top),
        w: Math.round(own.width), h: Math.round(own.height) });
    }
    return rows;
  });
}

/** Where the frame stands on the page: the pictures are of the page. */
export async function pageOffset(frame) {
  const box = frame.parentFrame() ? await (await frame.frameElement()).boundingBox() : null;
  return { x: Math.round(box?.x ?? 0), y: Math.round(box?.y ?? 0) };
}

/** A picture of the page at every size, `game_<size>.png` in `out`, then `each(size)`. A size without a width is a real
 * phone: it is pictured as it stands. */
export async function gameShots(page, sizes, out, settleMs = 2500, say = console.log, each = async () => {}) {
  const files = [];
  for (const [size, width, height] of sizes) {
    if (width) {
      // The site goes to full screen on Play: a window in full screen cannot be resized.
      await page.evaluate(() => document.fullscreenElement && document.exitFullscreen());
      await page.setViewportSize({ width, height });
    }
    await sleep(settleMs);
    const file = path.join(out, `game_${size}.png`);
    if (await picture(page, file, say)) files.push(file);
    await each(size);
  }
  return files;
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
    await clickInPlace(locator, { timeout });
    await sleep(2000);
    return true;
  } catch {
    return false;
  }
}

/** The slot page opened as a player does it, up to the loading of the game: cookies refused, 18+, English.
 * Returns the frame locator of the game. */
export async function openGame(page, url, stopped = () => null) {
  await page.goto(url);
  await press(page.getByRole('region', { name: /cookie/i }).getByRole('button', { name: /^reject$/i }), 15000, stopped);
  await press(page.getByRole('dialog').getByRole('button', { name: /\b18\b/ }), 15000, stopped);
  await press(page.getByRole('button', { name: /^en\b/i }).first(), 15000, stopped);
  await press(page.getByRole('button', { name: /^apply$/i }), 8000, stopped);
  return page.frameLocator("iframe[src*='spingogames.com']").frameLocator("iframe[src*='cloudfront.net']");
}

/** The sound window of the loaded game: false when a 429 or 403 stopped the run while it was awaited. */
export async function soundWindow(game, refused, timeoutMs = 90000) {
  try {
    await game.getByRole('button', { name: /^no$/i }).first().waitFor({ timeout: timeoutMs });
  } catch (error) {
    if (refused()) return false;
    throw error;
  }
  return true;
}

/** Yes or No still on screen: the game never left its start window, so its own buttons were not measured. */
export async function stillAtStart(frame) {
  return frame.getByRole('button', { name: /^(yes|no)$/i }).first().isVisible();
}

export async function main(argv, { androidApi = _android } = {}) {
  const value = (flag) => argv[argv.indexOf(flag) + 1];
  if (!argv.includes('--page-url') || !argv.includes('--out')) {
    console.error('usage: window_matrix.mjs --page-url <slot page> --out <dir> [--device "iPhone 13 landscape" | --android landscape]');
    return 2;
  }
  // Without a name the desktop matrix ran in silence and the asked phone was never measured.
  const device = argv.findIndex((a) => a === '--device' || a.startsWith('--device='));
  if (device >= 0 && (argv[device] !== '--device' || !argv[device + 1] || argv[device + 1].startsWith('--'))) {
    console.error('--device needs a name after a space: --device "iPhone 13 landscape"');
    return 2;
  }
  const out = value('--out');
  const shapes = argv.includes('--shapes') ? value('--shapes') : null;
  if (argv.includes('--shapes') && !argv.includes('--game')) {
    console.error('--shapes goes with --game');
    return 2;
  }
  let gameSizes;
  const [own, other] = argv.includes('--phone') ? [GAME_SIZES, GAME_WINDOWS] : [GAME_WINDOWS, GAME_SIZES];
  try {
    gameSizes = sizesFor(shapes, own);
  } catch (error) {
    try {
      sizesFor(shapes, other);
    } catch {
      console.error(error.message);
      return 2;
    }
    console.log(`no ${argv.includes('--phone') ? 'phone' : 'desktop'} size of shape ${shapes}`);
    return 0;
  }
  const turned = argv.includes('--android') ? value('--android') : null;
  const joined = argv.some((a) => a.startsWith('--android='));
  if (joined || (argv.includes('--android') && (device >= 0 || !['portrait', 'landscape'].includes(turned)))) {
    console.error('--android needs portrait or landscape, without --device');
    return 2;
  }
  const phone = turned ? (await androidApi.devices())[0] : null;
  if (turned && !phone) {
    console.error('NO_PHONE: no Android phone over adb');
    return 2;
  }
  const plan = turned ? { sizes: [[`android_${turned}`, null, null]], pictureAll: true } : planFor(argv.includes('--device') ? value('--device') : null);
  // --game on a phone size needs a phone: the same game lays itself out differently for a finger.
  if (argv.includes('--game') && argv.includes('--phone')) plan.context = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1, userAgent: devices['Pixel 7'].userAgent };
  mkdirSync(out, { recursive: true });
  let restore = null;
  const browser = phone ? null : await chromium.launch({ args: process.platform === 'win32' ? ['--enable-gpu', '--use-angle=d3d11', '--ignore-gpu-blocklist'] : [] });
  let context = null;
  try {
    if (phone) restore = await rotate(phone, turned); // inside: a turn that fails still lets the phone go
    context = phone ? await phone.launchBrowser() : await browser.newContext(plan.context);
    const page = await context.newPage();
    const stopped = watchStops(page);
    const refused = () => {
      const stop = stopped();
      if (stop) console.error(`capture failed (exit 5): ${stop}, stopped`);
      return Boolean(stop);
    };
    const game = await openGame(page, value('--page-url'), stopped);
    if (turned) await screenTurned(page, turned);
    console.log('waiting for the sound window (up to 90 s)');
    if (!(await soundWindow(game, refused))) return 5;
    await sleep(3000);
    if (refused()) return 5;
    if (argv.includes('--game')) {
      await press(game.getByRole('button', { name: /^no$/i }).first(), 8000, stopped);
      await press(game.getByRole('button', { name: /^(play|start|jugar)$/i }).first(), 6000, stopped);
      await sleep(4000);
      const hits = [];
      const texts = [];
      const frame = await gameFrame(page, 'cloudfront.net');
      const stuck = await stillAtStart(frame);
      const sizes = turned ? plan.sizes : gameSizes;
      const taken = await gameShots(page, sizes, out, 2500, console.log, async (size) => {
        const at = await pageOffset(frame);
        for (const row of await hitReport(frame)) {
          hits.push({ size, ...row, x: row.x + at.x, y: row.y + at.y });
          console.log(`${size}: ${row.share}% of "${row.button}" (lines ${row.from}-${row.to} of ${row.height} px) goes to "${row.by}"`);
        }
        for (const row of await textReport(frame)) {
          texts.push({ size, ...row, x: row.x + at.x, y: row.y + at.y });
          console.log(`${size}: ${row.kind}: ${row.text}`);
        }
      });
      const cell = (value) => `"${String(value).replaceAll('"', '""')}"`;
      writeFileSync(path.join(out, 'hits.csv'), ['size,button,taken_by,share,from_px,to_px,height_px,x,y,w,h',
        ...hits.map((h) => [h.size, cell(h.button), cell(h.by), h.share, h.from, h.to, h.height, h.x, h.y, h.w, h.h].join(','))].join('\n') + '\n');
      writeFileSync(path.join(out, 'text_issues.csv'), ['size,kind,text,x,y,w,h',
        ...texts.map((t) => [t.size, t.kind, cell(t.text), t.x, t.y, t.w, t.h].join(','))].join('\n') + '\n');
      console.log(`${taken.length} pictures of the game`);
      // The pictures are kept: on a phone held sideways the stuck window is the finding itself (BUG-07).
      if (stuck) console.log('the game did not start: its sound window was still on screen');
      return refused() ? 5 : taken.length && !stuck ? 0 : 1;
    }
    const frame = await gameFrame(page, 'cloudfront.net');
    const frameOf = () => frame;
    const rows = await measureSizes(page, frameOf, plan.sizes, /^(no|yes)$/i);
    writeFileSync(path.join(out, 'matrix.csv'), ['size,frame,button,top,bottom,on_screen',
      ...rows.map((r) => [r.size, r.frame, r.button, r.top ?? '', r.bottom ?? '', r.onScreen].join(','))].join('\n') + '\n');
    for (const [size, frame, verdict] of verdicts(rows)) {
      console.log(`${size} (${frame}): ${verdict}`);
      if (verdict === 'ok' && !plan.pictureAll) continue;
      const [, width, height] = plan.sizes.find(([name]) => name === size);
      if (width) await page.setViewportSize({ width, height });
      await sleep(1500);
      await picture(page, path.join(out, `${size}.png`));
    }
    return refused() ? 5 : exitCode(rows);
  } finally {
    if (phone) {
      // The settings go back and the phone is let go even when its browser is already dead. The tabs go first: every
      // launch adds an empty one and the run another, and Chrome keeps them all.
      await closeTestTabs(phone, context, { pageUrl: value('--page-url'), say: console.log });
      await context?.close().catch((error) => console.error(`phone browser not closed: ${error.message.split('\n')[0]}`));
      try {
        await restore?.();
      } finally {
        await phone.close();
      }
    } else await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2)).catch((error) => {
    console.error(String(error.message).split('\n')[0]);
    return 1;
  });
}
