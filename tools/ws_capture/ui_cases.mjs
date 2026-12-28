// Test cases that need hands in the game and no bet: smallest, largest and start bet with its step.
//
//   node tools/ws_capture/ui_cases.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir under the worklog>
//
// The limits come from the game's own initial_state. Writes <out>/ui_cases.json (verdict rows for ui_verdicts.py) and the
// pictures. Exit 0 measured, else capture's exit code.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture } from './capture.mjs';
import { gameFrame } from './window_matrix.mjs';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** The start bet, the bet after one "+", and both ends, read from the game's own bet button. */
export async function walkBets(frame, { paceMs = 2000, shot }) {
  const value = async () => Number((await frame.getByRole('button', { name: /^Bet [\d.,]+/ }).first().textContent()).match(/[\d.]+/)[0]);
  const seen = new Set();
  const press = async (name) => {
    const button = frame.getByRole('button', { name, exact: true }).first();
    if (!(await button.isEnabled())) return value();
    await button.click();
    await sleep(paceMs);
    const now = await value();
    seen.add(now);
    return now;
  };
  const toEnd = async (name) => {
    let at = await value();
    for (let step = 0; step < 60; step += 1) {
      const now = await press(name);
      if (now === at) break;
      at = now;
    }
    return at;
  };
  const first = await value();
  seen.add(first);
  await shot('start');
  const next = await press('Increase bet');
  const lowest = await toEnd('Decrease bet');
  await shot('min');
  const highest = await toEnd('Increase bet');
  await shot('max');
  return { first, next, lowest, highest, seen: [...seen].sort((a, b) => a - b) };
}

/** One verdict per limit case, against the numbers of initial_state. */
export function judgeBets({ first, next, lowest, highest, seen }, { minBet, maxBet, step, defaultBet }) {
  const onStep = (bet) => Math.abs(Math.round(bet / step) * step - bet) < 1e-9;
  const off = seen.filter((bet) => !onStep(bet));
  const row = (source, ok, fact, picture) => ({ case_key: `bet_limits|${source}`, status: ok ? 'pass' : 'fail', fact, picture });
  return [
    row('initial_state betLimits.minBet; REL-1.3', lowest === minBet, `кнопкою «−» дійшли до ${lowest} USD, у конфігу ${minBet}`, 'min'),
    row('initial_state betLimits.maxBet; REL-1.3', highest === maxBet, `кнопкою «+» дійшли до ${highest} USD, у конфігу ${maxBet}`, 'max'),
    row('initial_state betLimits.defaultBet, step; REL-1.3a', first === defaultBet && next > first && !off.length,
      `стартова ставка ${first} USD (у конфігу ${defaultBet}), після «+» ${next}; значень перевірено ${seen.length}, не кратних кроку ${step}: ${off.length}`, 'start'),
  ];
}

/** Two clicks on Spin, then Space and Enter, as fast as a nervous player: the game must take one bet. */
export async function spam(page, frame, { settleMs = 8000 } = {}) {
  const button = frame.getByRole('button', { name: 'Spin', exact: true }).first();
  await button.click();
  await button.click({ force: true, timeout: 2000 }).catch(() => {});
  await page.keyboard.press('Space');
  await page.keyboard.press('Enter');
  await sleep(settleMs);
}

export function judgeSpam(requests) {
  if (!requests) return [];
  return [{ case_key: 'balance|REL-1.7', status: requests === 1 ? 'pass' : 'fail', picture: 'spam',
    fact: `подвійний клік по Spin, пробіл та Enter: запитів spin до кінця раунду ${requests}` }];
}

/** Spin requests sent while the first round was open: a key after round_finished starts a new round by right. */
export function spinsOfFirstRound(frames) {
  let spins = 0;
  for (const line of frames.split('\n').filter(Boolean)) {
    const { dir, payload } = JSON.parse(line);
    if (dir !== 'out') continue;
    if (/\["spin"/.test(payload)) spins += 1;
    else if (/\["round_finished"/.test(payload) && spins) break;
  }
  return spins;
}

function limitsOf(framesPath) {
  for (const line of readFileSync(framesPath, 'utf8').split('\n')) {
    const found = line.includes('betLimits') && JSON.parse(line).payload.match(/"betLimits":(\{[^{}]*\})/);
    if (found) return JSON.parse(found[1]);
  }
  throw new Error('no betLimits in the recorded frames');
}

export async function main(argv, { captureRun = capture } = {}) {
  const value = (flag) => (argv.includes(flag) ? argv[argv.indexOf(flag) + 1] : null);
  const [url, out, slot, pictures] = ['--page-url', '--out', '--slot', '--pictures'].map(value);
  if (!url || !out || !slot || !pictures) {
    console.error('usage: ui_cases.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir> [--spam]');
    return 2;
  }
  mkdirSync(out, { recursive: true });
  mkdirSync(pictures, { recursive: true });
  const spamming = argv.includes('--spam');
  const relative = (name) => `${pictures.replace(/\\/g, '/').replace(/^.*?(tools\/testdata\/testing\/)/, '$1')}/${slot}_bet_${name}.jpg`;
  let walked = null;
  try {
    await captureRun({ url, outDir: path.join(out, 'run'), spins: 0, waitForGate: true, gateTimeoutS: 120, beforeClose: async (page) => {
      const frame = await gameFrame(page, 'cloudfront.net');
      for (const name of ['No', 'START', 'Play']) {
        const answer = frame.getByRole('button', { name, exact: true }).first();
        if (await answer.waitFor({ timeout: 20000 }).then(() => true, () => false)) {
          await answer.click();
          await sleep(2000);
        }
      }
      if (spamming) {
        await sleep(5000); // Milk ignored a click made right after its start window
        await spam(page, frame);
        await page.screenshot({ quality: 70, type: 'jpeg', path: path.join(pictures, `${slot}_bet_spam.jpg`) });
        return;
      }
      walked = await walkBets(frame, { shot: (name) => page.screenshot({ quality: 70, type: 'jpeg', path: path.join(pictures, `${slot}_bet_${name}.jpg`) }) });
    } });
  } catch (error) {
    console.error(`capture failed (exit ${error.exitCode ?? 1}): ${error.message.split('\n')[0]}`);
    return error.exitCode ?? 1;
  }
  const frames = path.join(out, 'run', 'frames.jsonl');
  if (spamming) {
    const rows = judgeSpam(spinsOfFirstRound(readFileSync(frames, 'utf8'))).map((r) => ({ ...r, picture: relative(r.picture) }));
    writeFileSync(path.join(out, 'ui_cases.json'), JSON.stringify({ slot, rows }, null, 2));
    console.log(`${slot}: ${rows.map((r) => r.status).join(' ') || 'no spin was sent'}`);
    return rows.length ? 0 : 1;
  }
  const limits = limitsOf(frames);
  const rows = judgeBets(walked, limits).map((r) => ({ ...r, picture: relative(r.picture) }));
  writeFileSync(path.join(out, 'ui_cases.json'), JSON.stringify({ slot, walked, limits, rows }, null, 2));
  console.log(`${slot}: ${rows.map((r) => r.status).join(' ')} | ${walked.lowest}..${walked.highest}, start ${walked.first}`);
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(await main(process.argv.slice(2)));
}
