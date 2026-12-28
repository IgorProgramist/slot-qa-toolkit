// The gamble cases of a slot, played with demo money: take the win, leave the panel alone, and double until both a win
// and a loss were seen.
//
//   node tools/ws_capture/gamble.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir under the worklog>
//
// Spins at the start bet until a win offers the gamble. Writes <out>/ui_cases.json and pictures. Exit 0 verdicts
// written, 1 none, else capture's exit code.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture } from './capture.mjs';
import { gameFrame } from './window_matrix.mjs';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const KEYS = {
  collect: 'gamble|initial_state gambleEnabled; lang_en.json GR_5, GR_8',
  idle: 'gamble|lang_en.json HTP_G5_BODY',
  steps: 'gamble|initial_state gambleEnabled, gambleMaxAttempts',
};

/** The server's answers in order, each with the balance it left behind. */
export function answersOf(frames) {
  const answers = [];
  for (const line of frames.split('\n').filter(Boolean)) {
    const { dir, ts, payload } = JSON.parse(line);
    if (dir !== 'in' || !payload.startsWith('43')) continue;
    for (const item of JSON.parse(payload.slice(payload.indexOf('[')))) {
      if (item?.data) answers.push({ event: item.event, ts, data: item.data, balance: item.data.player?.balance });
    }
  }
  return answers;
}

/** Null without a cash-out. Pass: one cash-out, and the balance grew by exactly its win. */
export function creditOf(answers, id) {
  const cashed = answers.filter((a) => a.event === 'gamble_cashout' && a.data.cashoutId === id);
  if (!cashed.length) return null;
  const before = answers.slice(0, answers.indexOf(cashed[0])).filter((a) => a.balance !== undefined).at(-1).balance;
  const { win } = cashed[0].data;
  const ok = cashed.length === 1 && Math.abs(cashed[0].balance - before - win) < 0.001;
  return { status: ok ? 'pass' : 'fail', fact: `за даними сервера: виграш ${win} USD, баланс ${before} → ${cashed[0].balance}, зарахувань ${cashed.length}` };
}

/** Null until both a doubling and a loss were answered. */
export function stepsOf(answers) {
  const last = {};
  let doubled = 0;
  let lost = 0;
  let wrong = 0;
  let longest = 0;
  for (const { event, data } of answers) {
    if (event === 'spin' && data.gamble) last[data.gamble.cashoutId] = data.win;
    if (event !== 'gamble_play') continue;
    longest = Math.max(longest, data.attempt);
    const before = last[data.cashoutId];
    if (data.result === 'win' && Math.abs(data.win - before * 2) < 0.001 && data.attempt <= data.maxAttempts) doubled += 1;
    else if (data.result !== 'win' && !data.win) lost += 1;
    else wrong += 1;
    last[data.cashoutId] = data.win;
  }
  const fact = `відповіді сервера: подвоєнь ${doubled}, програшів ${lost}, інших ${wrong}; найдовша серія ${longest} з 3`;
  if (wrong) return { status: 'fail', fact };
  return doubled && lost ? { status: 'pass', fact } : null;
}

/** One Spin, then wait. A Spin that got no answer is never followed by another: that could be a second bet. */
export async function spinOnce(click, answers, wait) {
  const before = answers();
  await click();
  await wait();
  if (answers() <= before) throw new Error('the last Spin got no answer: not pressing again');
}

/** A row for every case: one that saw nothing is written as not run with the reason, never left out. */
export function rowsOf(answers, played, relative) {
  const row = (key, verdict, name) => (verdict
    ? { case_key: key, ...verdict, picture: relative(name) }
    : { case_key: key, status: 'not_run', fact: 'у записі не видно потрібних відповідей сервера', picture: relative(name) });
  const auto = creditOf(answers, played.idle);
  return [
    row(KEYS.collect, creditOf(answers, played.collect), 'collect'),
    row(KEYS.idle, auto && { status: auto.status === 'pass' && played.closed ? 'pass' : 'fail', fact: `68 с без натискань, вікно ${played.closed ? 'закрилось само' : 'лишилось'}; ${auto.fact}` }, 'idle'),
    row(KEYS.steps, stepsOf(answers), 'steps'),
  ];
}

async function play(page, frame, frames, shoot, log) {
  const spinButton = frame.getByRole('button', { name: 'Spin', exact: true }).first();
  const gamble = frame.getByRole('button', { name: 'Gamble', exact: true }).first();
  const panel = frame.getByRole('dialog', { name: 'Cat or Dog' });
  const read = () => answersOf(readFileSync(frames, 'utf8'));
  /** Spin until a win offers the gamble, open its panel: the id the server gave that win. */
  const open = async () => {
    for (let spins = 0; spins < 60; spins += 1) {
      await spinOnce(() => spinButton.click(), () => read().filter((a) => a.event === 'spin').length, () => sleep(8000));
      if (await gamble.isEnabled()) break;
    }
    if (!(await gamble.isEnabled())) throw new Error('no win in 60 spins offered the gamble');
    await gamble.click();
    await panel.waitFor({ timeout: 10000 });
    await sleep(1500);
    return read().filter((a) => a.event === 'spin' && a.data.gamble).at(-1).data.gamble.cashoutId;
  };

  const collect = await open();
  await shoot('collect');
  await panel.getByRole('button', { name: /^Collect/ }).click();
  await sleep(6000);
  log(`collect: ${creditOf(read(), collect)?.fact}`);

  const idle = await open();
  await shoot('idle');
  await sleep(68000);
  const closed = !(await panel.isVisible());
  log(`idle: closed ${closed}, ${creditOf(read(), idle)?.fact}`);

  for (let round = 0; round < 8 && !stepsOf(read()); round += 1) {
    await open();
    for (let pick = 0; pick < 3; pick += 1) {
      const cat = panel.getByRole('button', { name: 'Cat', exact: true });
      if (!(await panel.isVisible()) || !(await cat.isVisible()) || !(await cat.isEnabled())) break;
      await cat.click();
      await sleep(8000);
      const answer = read().filter((a) => a.event === 'gamble_play').at(-1)?.data;
      await shoot('steps');
      if (!answer || answer.result !== 'win' || !answer.canContinue) break;
    }
    log(`steps: ${stepsOf(read())?.fact ?? 'both outcomes not seen yet'}`);
    if (await panel.isVisible()) {
      await panel.getByRole('button', { name: /^Collect|^Close/ }).first().click().catch(() => {});
      await sleep(5000);
    }
  }
  return { collect, idle, closed };
}

export async function main(argv, { captureRun = capture } = {}) {
  const value = (flag) => (argv.includes(flag) ? argv[argv.indexOf(flag) + 1] : null);
  const [url, out, slot, pictures] = ['--page-url', '--out', '--slot', '--pictures'].map(value);
  if (!url || !out || !slot || !pictures) {
    console.error('usage: gamble.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir>');
    return 2;
  }
  mkdirSync(out, { recursive: true });
  mkdirSync(pictures, { recursive: true });
  const frames = path.join(out, 'run', 'frames.jsonl');
  const relative = (name) => `${pictures.replace(/\\/g, '/').replace(/^.*?(tools\/testdata\/testing\/)/, '$1')}/${slot}_gamble_${name}.jpg`;
  let played = null;
  try {
    await captureRun({ url, outDir: path.join(out, 'run'), spins: 0, waitForGate: true, gateTimeoutS: 120, maxRequestsPerRun: 1000, beforeClose: async (page) => {
      const frame = await gameFrame(page, 'cloudfront.net');
      for (const name of ['No', 'START', 'Play']) {
        const answer = frame.getByRole('button', { name, exact: true }).first();
        if (await answer.waitFor({ timeout: 15000 }).then(() => true, () => false)) {
          await answer.click();
          await sleep(2000);
        }
      }
      await sleep(5000);
      const shoot = (name) => page.screenshot({ quality: 70, type: 'jpeg', path: path.join(pictures, `${slot}_gamble_${name}.jpg`) });
      played = await play(page, frame, frames, shoot, console.log);
    } });
  } catch (error) {
    console.error(`capture failed (exit ${error.exitCode ?? 1}): ${error.message.split('\n')[0]}`);
    return error.exitCode ?? 1;
  }
  const answers = answersOf(readFileSync(frames, 'utf8'));
  const rows = rowsOf(answers, played, relative);
  writeFileSync(path.join(out, 'ui_cases.json'), JSON.stringify({ slot, played, rows }, null, 2));
  console.log(`${slot}: ${rows.map((r) => `${r.case_key.split('|')[1].slice(-12)}=${r.status}`).join(' ')}`);
  return rows.some((r) => r.status === 'not_run') ? 1 : 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(await main(process.argv.slice(2)));
}
