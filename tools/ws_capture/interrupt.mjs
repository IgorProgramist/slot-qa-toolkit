// What a phone does to a player in the middle of a round: another app, a double tap, a finger held on Spin. The taps
// are real ones over adb. After each: how many bets went out, whether the round was answered and ended, and whether the
// balance on screen is the server one. Demo, play money.
//
//   node tools/ws_capture/interrupt.mjs --page-url https://atata.games/games/<slot>/play --out <dir> [--only app_switch]
//
// Exit 0 every scenario passed, 1 a failed or not observed one, else capture's exit code.
import { _android } from 'playwright';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture } from './capture.mjs';
import { spinsSent } from './screens.mjs';
import { gameFrame, pageOffset, picture } from './window_matrix.mjs';

const CHROME = 'am start -n com.android.chrome/com.google.android.apps.chrome.Main';

/** "24,999.95 USD" or "25K USD" (narrow screens) with the step of its last shown digit. */
export function parseMoney(text) {
  const found = /([\d][\d,]*)(\.\d+)?\s*(K)?\s*USD/i.exec(text ?? '');
  if (!found) return null;
  const scale = found[3] ? 1000 : 1;
  const value = Number(found[1].replaceAll(',', '') + (found[2] ?? '')) * scale;
  // A full number drops only trailing zeros ("25,000" is 25,000.00): it is read to the cent. "K" forms are steps.
  return { value, unit: found[3] ? scale / 10 ** (found[2] ? found[2].length - 1 : 0) : 0.01 };
}

export function shownMatches(shown, server) {
  const money = parseMoney(shown);
  return money !== null && Math.abs(money.value - server) < money.unit;
}

const lines = (frames) => frames.split('\n').filter(Boolean).map((line) => JSON.parse(line));

/** What the server said about a bet in the frames from line `from`: nothing older counts. */
export function roundAfter(frames, from = 0) {
  const seen = { answered: false, finished: false, balance: null, win: 0 };
  for (const { dir, payload } of lines(frames).slice(from)) {
    if (dir !== 'in') continue;
    for (const [, value] of payload.matchAll(/"balance":\s*"?([\d.]+)/g)) seen.balance = Number(value);
    if (/"event":\s*"spin"/.test(payload)) {
      seen.answered = true;
      seen.win = Number(/"totalWin":\s*"?([\d.]+)/.exec(payload)?.[1] ?? 0);
    }
    if (/"event":\s*"round_finished"/.test(payload)) seen.finished = true;
  }
  return seen;
}

export const serverBalance = (frames) => roundAfter(frames).balance;

export function judge({ bets, answered, finished, shown, server, win }) {
  if (bets > 1) return { verdict: 'fail', why: `${bets} bets from one action` };
  if (bets === 0) return { verdict: 'not observed', why: 'no bet went out' };
  if (!answered || !finished) return { verdict: 'not observed', why: answered ? 'the round did not end' : 'the bet got no answer' };
  if (server === null || parseMoney(shown) === null) return { verdict: 'not observed', why: 'no balance to compare' };
  // A win offered for a gamble is on the screen before the server credits it.
  if (!shownMatches(shown, server) && !shownMatches(shown, server + win)) return { verdict: 'fail', why: `the screen says ${shown.trim()}, the server ${server}` };
  if (parseMoney(shown).unit >= 100) return { verdict: 'pass', why: `one bet; the screen rounds the balance (${shown.trim()}), checked only to that step` };
  return { verdict: 'pass', why: 'one bet, the balance on screen is the server one' };
}

/** Where the page starts on the screen, from one tap: device pixels tapped, CSS pixels the page saw. */
export function offsetOfTap(device, seen, ratio) {
  return { x: device.x - seen.x * ratio, y: device.y - seen.y * ratio };
}

const focused = async (phone) => String(await phone.shell('dumpsys window | grep -m1 mCurrentFocus'));

/** Each makes one bet at most: `spin` taps Spin once, `spinPoint` is where Spin is on the screen. */
export const SCENARIOS = {
  async app_switch(phone, { spin, wait }) {
    await spin();
    await phone.shell('input keyevent KEYCODE_HOME');
    await wait(2000);
    if ((await focused(phone)).includes('com.android.chrome')) throw new Error('the game did not leave the screen');
    await wait(8000);
    await phone.shell(CHROME);
    await wait(3000);
    if (!(await focused(phone)).includes('com.android.chrome')) throw new Error('the game did not come back');
  },
  async double_tap(phone, { spinPoint: { x, y } }) {
    await phone.shell(`input tap ${x} ${y} && input tap ${x} ${y}`);
  },
  async long_press(phone, { spinPoint: { x, y } }) {
    await phone.shell(`input swipe ${x} ${y} ${x} ${y} 1500`);
  },
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function screenPointOfSpin(page, frame, phone) {
  const ratio = await page.evaluate(() => window.devicePixelRatio);
  // The calibration tap is swallowed whole: the game never sees it.
  await frame.evaluate(() => {
    window.__tap = null;
    const swallow = (event) => {
      if (event.type === 'pointerdown') window.__tap = { x: event.clientX, y: event.clientY };
      event.preventDefault();
      event.stopImmediatePropagation();
    };
    const types = ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchend', 'click'];
    for (const type of types) window.addEventListener(type, swallow, { capture: true, passive: false });
    window.__release = () => types.forEach((type) => window.removeEventListener(type, swallow, { capture: true }));
  });
  const tapped = { x: 540, y: 1100 };
  await phone.shell(`input tap ${tapped.x} ${tapped.y}`);
  await sleep(1500);
  const seen = await frame.evaluate(() => { window.__release(); return window.__tap; });
  if (!seen) throw new Error('the calibration tap did not reach the game');
  const at = await pageOffset(frame);
  const start = offsetOfTap(tapped, { x: seen.x + at.x, y: seen.y + at.y }, ratio);
  const box = await frame.getByRole('button', { name: 'Spin', exact: true }).first().boundingBox();
  return { x: Math.round(start.x + (box.x + box.width / 2) * ratio), y: Math.round(start.y + (box.y + box.height / 2) * ratio) };
}

async function shownBalance(frame) {
  const text = await frame.locator('body').innerText({ timeout: 4000 }).catch(() => '');
  return /balance\s*([\d.,]+K?\s*USD)/i.exec(text)?.[1] ?? '';
}

export async function main(argv, { captureRun = capture, androidApi = _android } = {}) {
  const value = (flag) => argv[argv.indexOf(flag) + 1];
  const only = argv.includes('--only') ? value('--only') : null;
  if (!argv.includes('--page-url') || !argv.includes('--out') || (only && !SCENARIOS[only])) {
    console.error(`usage: interrupt.mjs --page-url <slot page> --out <dir> [--only ${Object.keys(SCENARIOS).join('|')}]`);
    return 2;
  }
  const phone = (await androidApi.devices())[0];
  if (!phone) {
    console.error('NO_PHONE: no Android phone over adb');
    return 2;
  }
  const out = value('--out');
  const frames = path.join(out, 'run', 'frames.jsonl');
  const record = () => readFileSync(frames, 'utf8');
  mkdirSync(out, { recursive: true });
  const results = [];
  let kicked = false;
  try {
    ({ kicked = false } = await captureRun({
      url: value('--page-url'), outDir: path.join(out, 'run'), spins: 1, waitForGate: true, gateTimeoutS: 120, android: true,
      beforeClose: async (page) => {
        const frame = await gameFrame(page, 'cloudfront.net');
        await sleep(5000);
        const start = spinsSent(frames);
        const actions = { wait: sleep, spin: () => phone.shell(`input tap ${actions.spinPoint.x} ${actions.spinPoint.y}`) };
        for (const name of only ? [only] : Object.keys(SCENARIOS)) {
          // Found again each time: another app or a reload can move the page on the screen.
          actions.spinPoint = await screenPointOfSpin(page, frame, phone);
          const before = spinsSent(frames);
          const mark = lines(record()).length;
          await SCENARIOS[name](phone, actions);
          await sleep(15000);
          const round = roundAfter(record(), mark);
          const seen = { bets: spinsSent(frames) - before, answered: round.answered, finished: round.finished, win: round.win,
            shown: await shownBalance(frame), server: round.balance ?? serverBalance(record()) };
          const result = { scenario: name, spin_at: actions.spinPoint, ...seen, ...judge(seen) };
          results.push(result);
          console.log(`${name}: ${result.verdict}: ${result.why} (bets ${result.bets}, screen ${result.shown}, server ${result.server})`);
          await picture(page, path.join(out, `${name}.png`), console.log);
        }
        // A bet held back and sent late would stand in the next scenario's count: the total says it.
        const total = spinsSent(frames) - start;
        if (total > results.length) results.push({ scenario: 'all', verdict: 'fail', why: `${total} bets for ${results.length} actions` });
      },
    }));
  } catch (error) {
    console.error(`capture failed (exit ${error.exitCode ?? 1}): ${error.message.split('\n')[0]}`);
    return error.exitCode ?? 1;
  } finally {
    writeFileSync(path.join(out, 'interrupt.json'), `${JSON.stringify(results, null, 2)}\n`);
    await phone.close().catch(() => {});
  }
  if (kicked) {
    console.error('KICKED: another client took the demo, the scenarios are not of one game');
    return 4;
  }
  return results.length && results.every((r) => r.verdict === 'pass') ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2)).catch((error) => {
    console.error(String(error.message).split('\n')[0]);
    return 1;
  });
}
