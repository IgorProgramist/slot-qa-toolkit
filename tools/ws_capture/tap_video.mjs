// Bug videos with the tap drawn where it happens and a caption for each one.
//
//   node tools/ws_capture/tap_video.mjs --page-url <slot page> --out <dir> [--bug 20|16]
//
// 20: a 4:3 window of Joker Coin Extra Row, three clicks, none of them bets. 16: a 320x568 phone (emulated) and two
// touches on Spin of Joker Coin: the upper one opens the store, the lower one spins; one demo spin is made while the
// game is opened. For 20 no spin is made at all: the opening spin of capture.mjs would hit the covered Spin. Writes <dir>/video/*.webm and <dir>/taps.json. Exit 0 the bug is on the video, 1 it is not.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture } from './capture.mjs';
import { gameFrame } from './window_matrix.mjs';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** One caption at the top of the page, above the game and never in the way of a click. */
export async function caption(page, text) {
  await page.evaluate((words) => {
    let box = document.querySelector('[data-caption]');
    if (!box) {
      box = document.createElement('div');
      box.dataset.caption = '';
      box.style.cssText = 'position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:2147483647;pointer-events:none;'
        + 'background:#000d;color:#fff;font:700 clamp(13px,4vw,22px)/1.3 system-ui;padding:8px 14px;border-radius:10px;width:max-content;max-width:94%;text-align:center';
      document.documentElement.append(box);
    }
    box.textContent = words;
  }, text);
}

/** A finger-sized ring that pulses at the point, then a real click at that point. */
export async function tapAndShow(page, { x, y }, { settleMs = 2500, leadMs = settleMs && 900, touch = false } = {}) {
  await page.evaluate(([left, top]) => {
    document.querySelector('[data-tap]')?.remove();
    const ring = document.createElement('div');
    ring.dataset.tap = '';
    ring.style.cssText = `position:fixed;left:${left - 28}px;top:${top - 28}px;width:56px;height:56px;border-radius:50%;`
      + 'border:5px solid #ff2d2d;background:#ff2d2d55;box-shadow:0 0 0 3px #fff;z-index:2147483647;pointer-events:none';
    document.documentElement.append(ring);
    ring.animate([{ transform: 'scale(2.2)', opacity: 0 }, { transform: 'scale(1)', opacity: 1 }, { transform: 'scale(0.6)', opacity: 1 },
      { transform: 'scale(1)', opacity: 0.9 }], { duration: 900, fill: 'forwards' });
  }, [x, y]);
  await sleep(leadMs);
  await (touch ? page.touchscreen.tap(x, y) : page.mouse.click(x, y));
  await page.evaluate(() => { const ring = document.querySelector('[data-tap]'); setTimeout(() => ring?.remove(), 1000); });
  await sleep(settleMs);
}

const spinsSent = (frames) => readFileSync(frames, 'utf8').split('\n').filter(Boolean).map((line) => JSON.parse(line))
  .filter((f) => f.dir === 'out' && /\["spin"/.test(f.payload)).length;

/** Whether the video shows the bug: the steps made and the spin requests of the whole run (one opens the game). */
export function verdict(bug, steps, bets) {
  if (bug === '16') return steps.length === 2 && steps[0].store && !steps[1].store && bets === 2;
  return steps.length === 3 && steps.every((s, i) => (i < 2 ? s.was !== s.now : s.store)) && bets === 0;
}

async function record20(page, frame, log) {
  // Without an opening spin the start windows are still up: sound off, then Play.
  for (const name of ['No', 'Play']) {
    const answer = frame.getByRole('button', { name, exact: true }).first();
    if (await answer.waitFor({ timeout: 20000 }).then(() => true, () => false)) {
      await answer.click();
      await sleep(1500);
    }
  }
  const button = (name) => frame.getByRole('button', { name, exact: true }).first();
  const at = async (name, fx) => {
    const box = await button(name).boundingBox();
    return { x: box.x + box.width * fx, y: box.y + box.height / 2 };
  };
  const chance = frame.getByRole('button', { name: /double chance/i }).first();
  const state = async () => ((await chance.getAttribute('aria-pressed')) === 'true' ? 'on' : 'off');
  const steps = [];
  const step = async (name, point, before, after) => {
    await caption(page, before);
    await sleep(2000);
    const was = await state();
    await tapAndShow(page, point);
    const now = await state();
    const store = (await frame.getByRole('dialog').count()) > 0;
    await caption(page, after);
    await sleep(3000);
    steps.push({ name, point, was, now, store });
    log(`${name}: ${was} -> ${now}, a window open: ${store}`);
  };
  await step('spin', await at('Spin', 0.25), 'Тиснемо на кнопку Spin (ліва половина)', 'Спіну нема. Увімкнулась дорожча ставка «Double Chance»');
  await caption(page, 'Вимикаємо «Double Chance»');
  await tapAndShow(page, steps[0].point);
  await step('minus', await at('Decrease bet', 0.5), 'Тиснемо на «−», щоб зменшити ставку', 'Ставка не зменшилась. Знову увімкнулась дорожча ставка');
  await step('plus', await at('Increase bet', 0.5), 'Тиснемо на «+», щоб збільшити ставку', 'Замість ставки відкрився магазин');
  return steps;
}

async function record16(page, frame, log, bets) {
  const spin = frame.getByRole('button', { name: 'Spin', exact: true }).first();
  const box = await spin.boundingBox();
  const storeOpen = async () => (await frame.getByRole('dialog').count()) > 0;
  const steps = [];
  for (const [down, before, after] of [
    [10, 'Торкаємось кнопки Spin біля верхнього краю', 'Спіну нема. Відкрився магазин'],
    [box.height * 0.65, 'Торкаємось тієї самої кнопки трохи нижче', 'Тепер спін пішов'],
  ]) {
    await caption(page, before);
    await sleep(2000);
    const point = { x: box.x + box.width / 2, y: box.y + down };
    await tapAndShow(page, point, { touch: true, settleMs: 4000 });
    const step = { point, store: await storeOpen(), bets: bets() };
    await caption(page, after);
    await sleep(3000);
    steps.push(step);
    log(`${before}: store open ${step.store}, spins sent ${step.bets}`);
    if (step.store) {
      await frame.getByRole('button', { name: 'Close' }).last().click();
      await sleep(1500);
    }
  }
  return steps;
}

export async function main(argv, { captureRun = capture } = {}) {
  const value = (flag) => (argv.includes(flag) ? argv[argv.indexOf(flag) + 1] : null);
  const url = value('--page-url');
  const out = value('--out');
  const bug = value('--bug') ?? '20';
  if (!url || !out || !['16', '20'].includes(bug)) {
    console.error('usage: tap_video.mjs --page-url <slot page> --out <dir> [--bug 20|16]');
    return 2;
  }
  mkdirSync(out, { recursive: true });
  const frames = path.join(out, 'run', 'frames.jsonl');
  let steps = [];
  await captureRun({ url, outDir: path.join(out, 'run'), spins: bug === '16' ? 1 : 0, waitForGate: true, gateTimeoutS: 120, video: path.join(out, 'video'),
    ...(bug === '16' ? { device: 'iPhone SE' } : { viewport: '1024x768' }),
    beforeClose: async (page) => {
      const frame = await gameFrame(page, 'cloudfront.net');
      steps = bug === '16' ? await record16(page, frame, console.log, () => spinsSent(frames)) : await record20(page, frame, console.log);
    } });
  const bets = spinsSent(frames);
  const shown = verdict(bug, steps, bets);
  writeFileSync(path.join(out, 'taps.json'), JSON.stringify({ bug, steps, bets, shown }, null, 2));
  console.log(`spin requests in the whole run: ${bets}; the bug is on the video: ${shown}`);
  return shown ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(await main(process.argv.slice(2)));
}
