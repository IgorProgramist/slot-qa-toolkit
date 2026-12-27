// Every screen of a slot, opened one by one: the game upright and sideways, menu, paytable with each closed section, how
// to play, my bets, free bets, the bet panel, the store and its info buttons. A picture and the text of each are kept.
//
//   node tools/ws_capture/screens.mjs --page-url https://atata.games/games/<slot>/play --out <dir> [--lang es] [--android portrait | --viewport 1920x1080]
//
// The game is opened by capture.mjs (one demo spin, so that My bets has a row); without --android as a Pixel 7. In the
// walk nothing is bet (checked: more than the one demo spin fails the run): Spin, prices and autoplay are never pressed. text_issues.csv names texts
// that are cut, off screen or not filled in. Exit 0 every place opened, 1 a place not reached, else capture's exit code.
import { _android } from 'playwright';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture, clickInPlace } from './capture.mjs';
import { gameFrame, hitReport, pageOffset, picture, rotate, screenTurned, textReport } from './window_matrix.mjs';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
// The game's own class names are the same in every language; the button names are translated only in part.
const FOOTER = '.sui-btn-secondary, .sui-btn-primary, button[aria-label="Close"]';

/** The menu rows that are buttons, in the game's order: free bets, my bets, paytable, how to play. The switches above
 * them carry the same class and are not counted. */
const ICONS = { free_bets: 'rect[x="3.5"][y="8"]', my_bets: 'path[d^="M9 6.5h11"]', paytable: 'rect[x="2.5"][y="6"]', how_to_play: 'path[d^="M5 4.5A1.5"]' };
export const menuRow = (frame, name) => frame.locator('button.sui-menu__row').filter({ has: frame.locator(ICONS[name]) });

/** The menu button, by its three lines: its label is translated, and at a desktop width the last icon button is Autoplay,
 * which bets at once (seen 2026-12-27). */
export const menuButton = (frame) => frame.locator('button.sui-icon-btn').filter({ has: frame.locator('path[d^="M5 7h14"]') });

/** The store button of the game screen: its class, whatever element the slot draws it with. */
export const storeButton = (frame) => frame.locator('.sui-buy, .bonus-buy').first();

/** Open every closed section of the window on screen, one by one: [{name, text of the window after it}]. */
export async function openSections(frame, shot, settleMs = 1200) {
  const panel = frame.getByRole('dialog').last();
  if (!(await panel.count())) throw new Error('no open window');
  const sections = [];
  for (const button of await panel.locator('.sui-rules__summary').all()) {
    const name = (await button.textContent()).trim().replace(/\s+/g, ' ');
    await clickInPlace(button, { timeout: 6000 });
    await sleep(settleMs);
    sections.push({ name, text: await panel.innerText() });
    await shot(name);
  }
  return sections;
}

/** Each store card turned to its details and back: "i" on the front, "back" in the head of the other side (both sides
 * stay in the page). The price buttons have their own class and are never pressed. */
export async function openDetails(frame, shot, settleMs = 1500) {
  const cards = frame.getByRole('article');
  const count = await cards.count();
  for (let at = 0; at < count; at += 1) {
    await clickInPlace(cards.nth(at).locator('.sui-bonus__info'), { timeout: 6000 });
    await sleep(settleMs);
    await shot(at);
    await clickInPlace(cards.nth(at).locator('.sui-bonus__head button'), { timeout: 6000 });
    await sleep(settleMs);
  }
  return count;
}

/** How many spin requests the run sent: the capture makes one demo spin, the walk must add none. */
export function spinsSent(framesPath) {
  return readFileSync(framesPath, 'utf8').split('\n').filter(Boolean).map((line) => JSON.parse(line))
    .filter((frame) => frame.dir === 'out' && frame.payload.includes('["spin",')).length;
}

/** A place counts as opened only when its window is on screen: else the picture would be of the game. */
export async function opened(frame, what, timeoutMs = 4000) {
  await frame.getByRole('dialog').last().waitFor({ state: 'visible', timeout: timeoutMs })
    .catch(() => { throw new Error(`${what} did not open`); });
}

/** The largest scrolling box of the frame, walked screen by screen with a picture of each. */
async function scrolled(frame, shot, name) {
  for (let step = 0; step < 14; step += 1) {
    await shot(`${name}_${String(step).padStart(2, '0')}`);
    const more = await frame.evaluate(() => {
      const box = [...document.querySelectorAll('*'), document.scrollingElement]
        .filter((el) => el.scrollHeight > el.clientHeight + 40 && el.clientHeight > innerHeight * 0.4 && /auto|scroll/.test(getComputedStyle(el).overflowY))
        .sort((a, b) => b.clientHeight * b.clientWidth - a.clientHeight * a.clientWidth)[0];
      if (!box) return false;
      const before = box.scrollTop;
      box.scrollTop += Math.round(box.clientHeight * 0.85);
      return box.scrollTop > before;
    });
    if (!more) break;
  }
}

/** `check` with the game turned sideways after it has started: a real phone by its rotation, else the size a phone has
 * sideways with the browser bars (800x265). The old position comes back, also when the check fails. */
export async function sideways(page, phone, check, settleMs = 4000) {
  const before = page.viewportSize();
  const restore = phone ? await rotate(phone, 'landscape') : null;
  try {
    if (!phone) {
      await page.evaluate(() => document.fullscreenElement && document.exitFullscreen());
      await page.setViewportSize({ width: 800, height: 265 });
    } else await screenTurned(page, 'landscape');
    await sleep(settleMs);
    await check();
  } finally {
    if (restore) await restore();
    else await page.setViewportSize(before);
    await sleep(settleMs);
  }
}

/** All places of the game in `frame`; returns the ones that could not be reached. */
async function walk(page, frame, out, say, phone = null) {
  const file = (name) => name.replace(/[^\w.-]+/g, '_');
  const issues = [];
  const found = new Set();
  const shot = async (name) => {
    await sleep(900);
    await picture(page, path.join(out, `${file(name)}.png`), say);
    writeFileSync(path.join(out, `${file(name)}.txt`), await frame.locator('body').ariaSnapshot({ timeout: 4000 }).catch((e) => e.message));
    const at = await pageOffset(frame);
    for (const row of await textReport(frame)) {
      if (found.has(`${row.kind}|${row.text}`)) continue; // the same text on the next screen of a scroll
      found.add(`${row.kind}|${row.text}`);
      issues.push({ screen: name, ...row, x: row.x + at.x, y: row.y + at.y });
      say(`${name}: ${row.kind}: ${row.text}`);
    }
    say(`screen: ${name}`);
  };
  const tap = async (locator) => {
    await clickInPlace(locator, { timeout: 6000 });
    await sleep(1500);
  };
  const footer = () => frame.getByRole('dialog').last().locator(FOOTER);
  const close = () => tap(footer().last()).catch(() => page.keyboard.press('Escape'));
  /** False when the game's menu has no such row: that is said, not counted as a place missed. */
  const menu = async (name) => {
    await tap(menuButton(frame).first());
    if (name === 'paytable') await shot('menu');
    if (!(await menuRow(frame, name).count())) {
      say(`this game has no ${name} in its menu`);
      await close();
      return false;
    }
    await tap(menuRow(frame, name));
    // A row that did not open leaves the menu on screen: a picture of it must not pass for the asked place.
    if (await menuRow(frame, name).isVisible()) throw new Error(`menu row ${name} did not open`);
    await opened(frame, `menu row ${name}`);
    return true;
  };
  // Taps that go to another button: on the game itself only, behind an open window every button is covered.
  const hits = [];
  const zones = async (screen) => {
    const at = await pageOffset(frame);
    for (const row of await hitReport(frame)) {
      hits.push({ screen, ...row, x: row.x + at.x, y: row.y + at.y });
      say(`${screen}: ${row.share}% of "${row.button}" (lines ${row.from}-${row.to} of ${row.height} px) goes to "${row.by}"`);
    }
    await shot(screen);
  };
  const places = {
    main: async () => {
      await zones('main');
      await sideways(page, phone, () => zones('sideways'));
    },
    paytable: async () => {
      if (!(await menu('paytable'))) return;
      await scrolled(frame, shot, 'paytable');
      const sections = await openSections(frame, (name) => scrolled(frame, shot, `paytable_open_${name}`));
      writeFileSync(path.join(out, 'paytable_sections.json'), `${JSON.stringify(sections, null, 2)}\n`);
      say(`paytable sections opened: ${sections.map((s) => s.name).join(' | ')}`);
      await close();
    },
    how_to_play: async () => {
      if (!(await menu('how_to_play'))) return;
      await scrolled(frame, shot, 'how_to_play');
      await close();
    },
    my_bets: async () => {
      if (!(await menu('my_bets'))) return;
      await shot('my_bets');
      await close();
    },
    free_bets: async () => {
      if (!(await menu('free_bets'))) return;
      await shot('free_bets');
      await close();
    },
    bet: async () => {
      await tap(frame.locator('button.sui-field--button').first());
      await opened(frame, 'bet panel');
      await shot('bet_panel');
      await close();
    },
    // Autoplay is not walked: the button starts betting at once, it opens no panel (seen 2026-12-25).
    store: async () => {
      const buy = storeButton(frame);
      if (!(await buy.count())) return say('this game has no store');
      // Milk's button sways and never counts as stable: forced.
      await clickInPlace(buy, { timeout: 6000, force: true });
      await sleep(1500);
      await opened(frame, 'store');
      await scrolled(frame, shot, 'store');
      await openDetails(frame, (at) => scrolled(frame, shot, `store_info_${at}`));
      await close();
    },
  };
  const missed = [];
  for (const [name, open] of Object.entries(places)) {
    try {
      await open();
    } catch (error) {
      missed.push(name);
      say(`not reached: ${name}: ${error.message.split('\n')[0]}`);
      await close().catch(() => {});
    }
  }
  const cell = (value) => `"${String(value).replaceAll('"', '""')}"`;
  writeFileSync(path.join(out, 'text_issues.csv'), ['screen,kind,text,x,y,w,h',
    ...issues.map((i) => [cell(i.screen), i.kind, cell(i.text), i.x, i.y, i.w, i.h].join(','))].join('\n') + '\n');
  writeFileSync(path.join(out, 'hits.csv'), ['screen,button,taken_by,share,from_px,to_px,height_px,x,y,w,h',
    ...hits.map((h) => [h.screen, cell(h.button), cell(h.by), h.share, h.from, h.to, h.height, h.x, h.y, h.w, h.h].join(','))].join('\n') + '\n');
  return missed;
}

export async function main(argv, { captureRun = capture, androidApi = _android } = {}) {
  const value = (flag) => argv[argv.indexOf(flag) + 1];
  const turned = argv.includes('--android') ? value('--android') : null;
  const joined = argv.some((a) => a.startsWith('--android='));
  if (joined || !argv.includes('--page-url') || !argv.includes('--out') || (argv.includes('--android') && !['portrait', 'landscape'].includes(turned))) {
    console.error('usage: screens.mjs --page-url <slot page> --out <dir> [--lang es] [--android portrait|landscape]');
    return 2;
  }
  const out = value('--out');
  const lang = argv.includes('--lang') ? value('--lang') : 'en';
  // A computer window of that size instead of the phone: some windows are drawn only there.
  const viewport = argv.includes('--viewport') ? value('--viewport') : null;
  mkdirSync(out, { recursive: true });
  const phone = turned ? (await androidApi.devices())[0] : null;
  if (turned && !phone) {
    console.error('NO_PHONE: no Android phone over adb');
    return 2;
  }
  let restore = null;
  let missed = null;
  let kicked = false;
  try {
    if (phone) restore = await rotate(phone, turned);
    // The capture opens the game (dialogs, language, sound, one demo spin) and hands the open page to the walk.
    ({ kicked = false } = await captureRun({
      url: value('--page-url'), outDir: path.join(out, 'run'), spins: 1, lang, waitForGate: true, gateTimeoutS: 120,
      ...(turned ? { android: true } : viewport ? { viewport } : { device: 'Pixel 7' }),
      beforeClose: async (page) => {
        // A phone that kept the other way round would be walked and named as the asked one.
        if (turned) await screenTurned(page, turned);
        missed = await walk(page, await gameFrame(page, 'cloudfront.net'), out, console.log, phone);
      },
    }));
  } catch (error) {
    console.error(`capture failed (exit ${error.exitCode ?? 1}): ${error.message.split('\n')[0]}`);
    return error.exitCode ?? 1;
  } finally {
    try {
      await restore?.();
    } finally {
      await phone?.close();
    }
  }
  if (kicked) {
    console.error('KICKED: another client took the demo during the walk, the pictures are not of the game');
    return 4;
  }
  const spins = spinsSent(path.join(out, 'run', 'frames.jsonl'));
  if (spins > 1) {
    console.error(`the walk made a bet: ${spins} spin requests for the one demo spin of the run`);
    return 1;
  }
  console.log(missed.length ? `not reached: ${missed.join(', ')}` : 'every place opened');
  return missed.length ? 1 : 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2)).catch((error) => {
    console.error(String(error.message).split('\n')[0]);
    return 1;
  });
}
