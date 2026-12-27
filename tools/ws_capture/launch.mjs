// Plays one slot through the demo's own "Launch settings" window: a currency and, if asked, free bets. Records it.
//
//   node tools/ws_capture/launch.mjs --slot slot_milk --currency UAH [--free-bets 5] [--spins 1] --out <new folder>
//
// Play money only. With --free-bets the free bets are played to the end and collected, then --spins paid spins are
// made. The bet is then walked down and up without a spin and the bet list is pictured. tools/launch_check.py reads
// the result.
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { capture } from './capture.mjs';

const PAUSE = 2000; // between two presses (D-055)

export function parseArgs(argv) {
  const args = { freeBets: 0, spins: 1 };
  for (let i = 0; i < argv.length; i += 2) {
    const [flag, value] = [argv[i], argv[i + 1]];
    if (flag === '--slot') args.slot = value;
    else if (flag === '--currency') args.currency = value;
    else if (flag === '--out') args.out = value;
    else if (flag === '--free-bets') args.freeBets = Number(value);
    else if (flag === '--spins') args.spins = Number(value);
    else throw new Error(`unknown argument ${flag}`);
  }
  if (!args.slot || !args.currency || !args.out) throw new Error('--slot, --currency and --out are needed');
  if (![0, 1, 5, 10, 50].includes(args.freeBets)) throw new Error('--free-bets is 0, 1, 5, 10 or 50: the window offers no other');
  return args;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// A game whose config has freeBetsEnabled false shows no switch (Temple of Minotaur): 0 free bets are then played.
export async function setFreeBets(window, count, log) {
  const free = window.getByRole('switch', { name: 'Free Bets' });
  if (!(await free.isVisible())) {
    log('no free bets are offered for this game');
    return 0;
  }
  if ((await free.isChecked()) !== count > 0) await free.click();
  if (count) {
    await sleep(PAUSE);
    await window.getByRole('button', { name: String(count), exact: true }).first().click();
  }
  return count;
}

async function play(page, args, log) {
  await sleep(3000);
  await page.getByRole('button', { name: /^Launch settings/ }).click();
  await sleep(PAUSE);
  const window = page.getByRole('dialog').last();
  await window.getByRole('button', { name: new RegExp(args.currency) }).first().click();
  await sleep(PAUSE);
  const freeBets = await setFreeBets(window, args.freeBets, log);
  await sleep(PAUSE);
  await window.getByRole('button', { name: 'Apply and restart' }).click();
  await sleep(20000);
  const frame = () => page.frames().find((f) => f.url().includes('cloudfront.net'));
  const button = (name) => frame().getByRole('button', { name, ...(typeof name === 'string' ? { exact: true } : {}) }).first();
  const pressIfShown = async (name, wait = 0) => {
    const shown = wait
      ? await button(name).waitFor({ timeout: wait }).then(() => true, () => false)
      : await button(name).isVisible().catch(() => false);
    if (!shown || !(await button(name).isEnabled().catch(() => false))) return false;
    await sleep(PAUSE);
    await button(name).click();
    log('pressed', name);
    await sleep(PAUSE);
    return true;
  };
  for (const name of ['No', 'START', 'Play']) await pressIfShown(name, 8000);
  // A window that takes the place of Spin (Collect after the free bets) is looked for again, not clicked through.
  const spin = async () => {
    await button('Spin').click({ timeout: 30000 }).catch((e) => log('spin not pressable', e.message.split('\n')[0]));
    await sleep(9000);
  };
  const shot = (name) => page.screenshot({ path: path.join(args.out, `${name}.png`) });
  if (freeBets) {
    await pressIfShown('Take', 25000);
    await shot('free_bets_taken');
    let collected = false;
    // a few spins more than granted: a feature inside a free bet can take a press of its own
    for (let i = 0; i < freeBets + 8 && !collected; i += 1) {
      // with nothing won the window of the last free bet says OK instead of Collect (3 Sekhmet's Jugs)
      collected = await pressIfShown(/^(Collect|OK)$/, 3000);
      if (!collected) await spin();
      else await sleep(4000);
    }
    log('collected', collected);
    await shot('free_bets_collected');
  }
  for (let i = 0; i < args.spins; i += 1) await spin();
  await shot('after_spins');
  const bet = async () => (await button(/^Bet /).getAttribute('aria-label').catch(() => null))
    ?? (await button(/^Bet /).innerText().catch(() => '?')).replace(/\s+/g, ' ');
  const state = async (note) => log('bet', note, JSON.stringify({
    bet: await bet(),
    minus: await button(/decrease bet/i).isEnabled().catch(() => 'none'),
  }));
  await state('start');
  await pressIfShown(/decrease bet/i);
  await state('after minus');
  await pressIfShown(/increase bet/i);
  await state('after plus');
  await pressIfShown(/decrease bet/i);
  await state('after minus again');
  if (await pressIfShown(/^Bet /)) await shot('bet_list');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const log = (...a) => console.log(...a);
  try {
    const args = parseArgs(process.argv.slice(2));
    await capture({
      url: `https://atata.games/games/${args.slot}/play`, outDir: args.out, spins: 0, waitForGate: true, gateTimeoutS: 120,
      maxRequestsPerRun: 1000, beforeClose: (page) => play(page, args, log),
    });
    log('done');
  } catch (error) {
    log('failed', error.code ?? '', error.message.split('\n')[0]);
    process.exitCode = error.exitCode ?? 1;
  }
}
