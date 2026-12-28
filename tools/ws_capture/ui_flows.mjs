// The test cases that need a chain of actions and no cheat: turbo, a window resized during a spin, bet history and
// replay, F5 during a spin, the sound choice after a reload. Judged by the server's answers; a picture of each is kept.
//
//   node tools/ws_capture/ui_flows.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir>
//
// Verdicts go to <out>/ui_cases.json, which tools/test_cases/ui_verdicts.py merges. Play-money demo, a few spins.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture } from './capture.mjs';
import { answersOf } from './gamble.mjs';
import { gameFrame } from './window_matrix.mjs';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const same = (a, b) => Math.abs(a - b) < 0.001;
const row = (case_key, ok, fact, picture) => ({ case_key, status: ok ? 'pass' : 'fail', fact, picture });

/** Each round in order: what the server said and how long the game took from the request to round_finished. */
export function roundsOf(frames) {
  const rounds = [];
  let asked = null;
  for (const line of frames.split('\n').filter(Boolean)) {
    const { dir, ts, payload } = JSON.parse(line);
    if (dir === 'out' && payload.includes('["spin"')) asked = Date.parse(ts);
    if (dir === 'out' && payload.includes('["round_finished"') && rounds.length) rounds.at(-1).ms ??= Date.parse(ts) - rounds.at(-1).asked;
    for (const { event, data, balance } of answersOf(line)) {
      if (event !== 'spin') continue;
      // round_finished answers with no balance: a win is first seen in what the next spin started from.
      if (rounds.length) rounds.at(-1).final = Math.round((balance + data.stake) * 100) / 100;
      rounds.push({ ulid: data.ulid, bet: data.bet, stake: data.stake, win: data.win, after: balance, final: undefined, asked });
    }
  }
  return rounds.map(({ asked: _, ...round }) => round);
}

export function judgeHistory(played, history, rows) {
  if (!played.length) return null;
  const missing = played.filter((r) => !history.some((h) => h.ulid === r.ulid && same(h.bet, r.bet) && same(h.win, r.win)));
  return row('history|REL-8.1; rules text', !missing.length && rows >= played.length,
    `зіграно ${played.length} раунд(и), рядків в історії на екрані ${rows}; не знайдено з тими самими id, ставкою та виграшем: ${missing.length}`, 'history');
}

export function judgeReplay({ shown, spins, before, after }) {
  return row('history|REL-8.3', shown && !spins && same(before, after),
    `реплей ${shown ? 'показано' : 'не показано'}; запитів спіну під час реплею ${spins}; баланс ${before} → ${after}`, 'replay');
}

// The cases each step owes: a step that throws or cannot judge still writes them, as not run.
const STEP_CASES = {
  turbo: [['turbo|REL-6.1', 'turbo']],
  resize: [['layout|REL-10.4', 'resize']],
  autoplay: [['autoplay|lang_en.json PT_INFO_AUTO', 'autoplay'], ['autoplay|lang_en.json PT_BUY_BODY', 'autoplay']],
  history: [['history|REL-8.1; rules text', 'history'], ['history|REL-8.3', 'replay']],
  reload: [['reconnect|REL-8.5; rules text', 'reload'], ['sound|REL-6.2', 'reload']],
};

export function unrun(rows, step, reason) {
  const have = new Set(rows.map((r) => r.case_key));
  return (STEP_CASES[step] ?? []).filter(([key]) => !have.has(key))
    .map(([case_key, picture]) => ({ case_key, status: 'not_run', fact: `крок ${step} не дав вердикту: ${reason}`, picture }));
}

/** The replay view writes "Replay" as a label; a button of that name is only the way into it. */
export async function replayShown(frame) {
  return frame.getByText(/^replay$/i).evaluateAll((all) => all.some((e) => !e.closest('button,[role=button]') && e.checkVisibility()));
}

/** `normal` and `turbo` are rounds of roundsOf; only two rounds of the same kind (won or not) can be timed against each other. */
export function judgeTurbo(normal, turbo) {
  if (normal?.final === undefined || turbo?.final === undefined || (normal.win > 0) !== (turbo.win > 0)) return null;
  const adds = (r) => same(r.final, r.after + r.win);
  return row('turbo|REL-6.1', adds(normal) && adds(turbo) && turbo.ms < normal.ms,
    `баланс сходиться без Turbo: ${adds(normal) ? 'так' : 'ні'}, з Turbo: ${adds(turbo) ? 'так' : 'ні'}; раунд ${normal.ms} мс без Turbo, ${turbo.ms} мс з Turbo`, 'turbo');
}

export function judgeSound({ first, chosen, reloaded, asked }) {
  if (first === chosen) return null;
  if (asked) {
    return { case_key: 'sound|REL-6.2', status: 'not_applicable', picture: 'reload',
      fact: `після перезавантаження гра знову питає «Play with sound?», тож звук задає відповідь на це вікно; вибране «${chosen}» перевірити нема як` };
  }
  return row('sound|REL-6.2', reloaded === chosen, `кнопка звуку: було «${first}», вибрано «${chosen}», після перезавантаження «${reloaded}»`, 'reload');
}

export function judgeReload({ requests, round, start, balance }) {
  if (!requests || !round) return null;
  const expected = round.after + round.win;
  const fact = `запитів спіну ${requests}; за відповіддю сервера баланс ${expected}, після F5 ${balance}`;
  if (requests !== 1) return row('reconnect|REL-8.5; rules text', false, fact, 'reload');
  if (!same(balance, expected) && same(balance, start)) {
    return { case_key: 'reconnect|REL-8.5; rules text', status: 'not_applicable', picture: 'reload',
      fact: `${fact}: демо відкрилось наново зі стартовим балансом ${start}, порівняти раунд нема з чим` };
  }
  return row('reconnect|REL-8.5; rules text', same(balance, expected), fact, 'reload');
}

export function judgeResize({ finished, hidden }) {
  return row('layout|REL-10.4', finished && !hidden.length,
    `вікно змінено під час спіну: раунд ${finished ? 'закінчився' : 'не закінчився'}; за екраном: ${hidden.join(', ') || 'нічого'}`, 'resize');
}

export function judgeAutoGamble(rounds, offered) {
  const wins = rounds.filter((r) => r.win > 0 && r.final !== undefined);
  if (!wins.length) return null;
  const unpaid = wins.filter((r) => !same(r.final, r.after + r.win));
  return row('autoplay|lang_en.json PT_INFO_AUTO', !offered && !unpaid.length,
    `під Autoplay раундів ${rounds.length}, виграшних ${wins.length}; кнопка Gamble ${offered ? 'була доступна' : 'не з\'являлась'}; незарахованих виграшів ${unpaid.length}`, 'autoplay');
}

export function judgeAutoBuy({ present, open, control }) {
  if (!present || !control) return null;
  return row('autoplay|lang_en.json PT_BUY_BODY', !open, `під Autoplay вікно купівлі бонусу ${open ? 'відкрилось' : 'не відкривається'}`, 'autoplay_buy');
}

export async function openHistory(frame, { paceMs = 2000 } = {}) {
  await frame.getByRole('button', { name: 'Menu', exact: true }).first().click({ force: true });
  await sleep(paceMs);
  await frame.getByRole('button', { name: 'My bets' }).first().click({ force: true });
  await sleep(paceMs);
  return frame.getByRole('dialog', { name: 'My bets' }).getByRole('listitem').count();
}

/** Some games keep the replay on screen until it is closed; its cross hides Spin until then. */
export async function leaveReplay(frame, { paceMs = 2000 } = {}) {
  const spin = frame.getByRole('button', { name: 'Spin', exact: true }).first();
  for (let attempt = 0; attempt < 3 && !(await spin.isVisible()); attempt += 1) {
    const cross = frame.getByRole('button', { name: /close|exit|stop/i }).first();
    if (await cross.isVisible()) await cross.click({ force: true });
    await sleep(paceMs);
  }
  console.log(`after replay: ${(await frame.getByRole('button').evaluateAll((all) => all.map((b) => b.ariaLabel || b.textContent.trim()).filter(Boolean))).join(' | ')}`);
}

export async function soundState(frame) {
  const button = frame.getByRole('button', { name: /^Sound (on|off)$/ }).first();
  return `${(await button.getAttribute('aria-label')) ?? (await button.textContent()).trim()}:${await button.getAttribute('aria-pressed')}`;
}

/** True when nothing lies over the element: a button under a start window is enabled and still not to be pressed. */
export async function onTop(locator) {
  return locator.evaluate((el) => {
    const box = el.getBoundingClientRect();
    const hit = el.ownerDocument.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    return el === hit || el.contains(hit);
  }, undefined, { timeout: 2000 }).catch(() => false);
}

/** The start windows of the game, whichever come, until Spin can be pressed. */
async function enter(page, { timeoutMs = 120000, answered = [] } = {}) {
  const names = [/18\+/, /^Reject/, /^apply$/i, /^No$/, /^START$/, /^Play$/];
  const until = Date.now() + timeoutMs;
  while (Date.now() < until) {
    let pressed = false;
    for (const frame of page.frames()) {
      for (const name of names) {
        const button = frame.getByRole('button', { name }).first();
        if (!pressed && await button.isVisible().catch(() => false)) {
          pressed = await button.click({ timeout: 5000, force: true }).then(() => true, () => false);
          if (pressed) answered.push(String(name));
        }
      }
    }
    if (!pressed) {
      const frame = page.frames().find((f) => f.url().includes('cloudfront.net'));
      const spin = frame?.getByRole('button', { name: 'Spin', exact: true }).first();
      if (spin && await spin.isEnabled({ timeout: 2000 }).catch(() => false) && await onTop(spin)) {
        await sleep(5000); // Milk ignored a click made right after its start window
        if (await onTop(spin)) return frame; // a late start window may have come meanwhile
      }
    }
    await sleep(2000);
  }
  throw new Error('the game did not come to the Spin button');
}

export async function main(argv, { captureRun = capture } = {}) {
  const value = (flag) => (argv.includes(flag) ? argv[argv.indexOf(flag) + 1] : null);
  const [url, out, slot, pictures] = ['--page-url', '--out', '--slot', '--pictures'].map(value);
  if (!url || !out || !slot || !pictures) {
    console.error('usage: ui_flows.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir>');
    return 2;
  }
  mkdirSync(out, { recursive: true });
  mkdirSync(pictures, { recursive: true });
  const file = path.join(out, 'run', 'frames.jsonl');
  const read = () => readFileSync(file, 'utf8');
  const rows = [];
  const broken = [];
  const relative = (name) => `${pictures.replace(/\\/g, '/').replace(/^.*?(tools\/testdata\/testing\/)/, '$1')}/${slot}_flow_${name}.jpg`;
  const add = (verdict) => { if (verdict) rows.push({ ...verdict, picture: relative(verdict.picture) }); };
  const save = () => writeFileSync(path.join(out, 'ui_cases.json'), JSON.stringify({ slot, rows }, null, 2));
  try {
    await captureRun({ url, outDir: path.join(out, 'run'), spins: 0, waitForGate: true, gateTimeoutS: 120, maxRequestsPerRun: 1000, beforeClose: async (page) => {
      const shoot = (name) => page.screenshot({ quality: 70, type: 'jpeg', path: path.join(pictures, `${slot}_flow_${name}.jpg`) });
      const step = async (name, body) => { // one broken flow must not lose the verdicts of the others
        let reason = 'даних для оцінки нема';
        try { await body(); console.log(`${name}: done`); } catch (error) {
          reason = error.message.split('\n')[0];
          broken.push(name);
          console.log(`${name}: not run, ${error.message.split('\n')[0]}`);
          await page.screenshot({ type: 'jpeg', quality: 50, path: path.join(out, `failed_${name}.jpg`) }).catch(() => {});
          writeFileSync(path.join(out, `failed_${name}.txt`), error.message);
        }
        unrun(rows, name, reason).forEach(add);
        save();
      };
      let frame = await enter(page);
      // Milk's Spin sways and never counts as stable: the click is forced, what it did is read from the server.
      const press = (name) => frame.getByRole('button', { name, exact: true }).first().click({ force: true });
      const spin = async (during) => {
        const before = roundsOf(read()).length;
        await press('Spin');
        if (during) await during();
        const started = Date.now();
        while (Date.now() - started < 90000) {
          const last = roundsOf(read()).slice(before).at(-1);
          // Milk holds a win for the Gamble choice (round_finished after about 68 s); the next Spin takes it.
          if (last && (last.ms !== undefined || (last.win > 0 && Date.now() - started > 12000))) {
            await sleep(3000);
            return roundsOf(read()).at(-1);
          }
          await sleep(1000);
        }
        return null;
      };
      /** The first round without a win, so that both times are of the same kind. */
      const losing = async () => {
        for (let attempt = 0; attempt < 6; attempt += 1) {
          const round = await spin();
          if (!round || !round.win) return round;
        }
        return null;
      };
      await step('turbo', async () => {
        const normal = await losing();
        await press('Turbo');
        await sleep(2000);
        const turbo = await losing();
        await shoot('turbo');
        await press('Turbo');
        await sleep(2000);
        await spin(); // the balance of this one shows whether the turbo round was credited
        const seen = (round) => roundsOf(read()).find((r) => r.ulid === round?.ulid);
        add(judgeTurbo(seen(normal), seen(turbo)));
      });
      await step('resize', async () => {
        const size = page.viewportSize();
        let hidden = [];
        const round = await spin(async () => {
          await sleep(300);
          await page.setViewportSize({ width: 800, height: 600 });
        });
        for (const name of ['Spin', 'Increase bet', 'Menu']) {
          const box = await frame.getByRole('button', { name, exact: true }).first().boundingBox();
          if (!box || box.x < 0 || box.y < 0 || box.x + box.width > 800 || box.y + box.height > 600) hidden.push(name);
        }
        await shoot('resize');
        await page.setViewportSize(size);
        await sleep(3000);
        add(judgeResize({ finished: Boolean(round), hidden }));
      });
      await step('autoplay', async () => {
        const before = roundsOf(read()).length;
        const gamble = frame.getByRole('button', { name: /^Gamble/ }).first();
        const buy = frame.getByRole('button', { name: /^(Buy bonus|STORE)$/i }).first();
        const present = await buy.isVisible().catch(() => false);
        let offered = false;
        let open = false;
        let tried = false;
        /** A real mouse press where the store button is (a canvas button ignores a click on its hidden element); true if a window came. */
        const openStore = async (shot) => {
          const windows = await frame.getByRole('dialog').count();
          const box = await buy.boundingBox();
          if (!box) return false;
          await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
          await sleep(2500);
          const came = (await frame.getByRole('dialog').count()) > windows;
          if (shot) await shoot(shot);
          if (came) await frame.getByRole('button', { name: 'Close', exact: true }).first().click({ force: true, timeout: 3000 }).catch(() => {});
          await sleep(1500);
          return came;
        };
        await press('Autoplay');
        const until = Date.now() + 90000;
        while (Date.now() < until) {
          await sleep(500);
          if (await gamble.isEnabled({ timeout: 200 }).catch(() => false) && await onTop(gamble)) offered = true;
          const rounds = roundsOf(read()).slice(before);
          if (present && !tried && rounds.length) {
            tried = true;
            open = await openStore('autoplay_buy');
          }
          if (rounds.length >= 3 && rounds.slice(0, -1).some((r) => r.win > 0)) break;
          if (rounds.length >= 25) break;
        }
        await shoot('autoplay');
        // While autoplay runs the centre button is no longer called Spin: it says stop, else the lit Autoplay button ends it.
        const halt = frame.getByRole('button', { name: /stop/i }).first();
        console.log(`buttons under autoplay: ${(await frame.getByRole('button').evaluateAll((all) => all.map((b) => b.ariaLabel || b.textContent.trim()).filter(Boolean))).join(' | ')}`);
        if (await halt.isVisible().catch(() => false)) await halt.click({ force: true });
        else await press('Autoplay');
        await sleep(8000);
        const stopped = roundsOf(read()).length;
        await sleep(8000);
        if (roundsOf(read()).length !== stopped) {
          await press('Autoplay');
          throw new Error('autoplay did not stop on the centre button');
        }
        await spin(); // the balance of this one shows whether the last win of autoplay was credited
        const rounds = roundsOf(read()).slice(before, -1);
        add(judgeAutoGamble(rounds, offered));
        if (tried) add(judgeAutoBuy({ present, open, control: await openStore('store') }));
      });
      await step('history', async () => {
        const played = roundsOf(read());
        const shown = await openHistory(frame);
        await shoot('history');
        const history = answersOf(read()).filter((a) => a.event === 'my_bets').at(-1)?.data ?? [];
        add(judgeHistory(played, history, shown));
        const balance = async () => Number((await frame.locator('body').innerText()).match(/Balance\s*([\d,.]+)/i)[1].replace(/,/g, ''));
        const before = await balance();
        const spins = roundsOf(read()).length;
        await frame.getByRole('button', { name: 'Replay' }).first().click({ force: true });
        await sleep(2000);
        const marked = await replayShown(frame);
        await shoot('replay');
        await sleep(12000);
        add(judgeReplay({ shown: marked, spins: roundsOf(read()).length - spins, before, after: await balance() }));
        await leaveReplay(frame);
      });
      // One F5 for both cases: each load of a game is hundreds of requests and a run stops at 1000.
      await step('reload', async () => {
        const first = await soundState(frame);
        await frame.getByRole('button', { name: /^Sound (on|off)$/ }).first().click({ force: true });
        await sleep(2000);
        const chosen = await soundState(frame);
        const rounds = roundsOf(read()).length;
        await press('Spin');
        await sleep(400);
        await page.reload();
        const answered = [];
        frame = await enter(page, { answered });
        await sleep(8000);
        await shoot('reload');
        const all = roundsOf(read());
        const start = answersOf(read()).find((a) => a.event === 'initial_state' && a.balance !== undefined)?.balance;
        const balance = answersOf(read()).filter((a) => a.balance !== undefined).at(-1)?.balance;
        add(judgeReload({ requests: all.length - rounds, round: all[rounds], start, balance }));
        add(judgeSound({ first, chosen, reloaded: await soundState(frame), asked: answered.includes(String(/^No$/)) }));
      });
    } });
  } catch (error) {
    console.error(`capture failed (exit ${error.exitCode ?? 1}): ${error.message.split('\n')[0]}`);
    return error.exitCode ?? 1;
  }
  save();
  console.log(`${slot}: ${rows.map((r) => `${r.case_key.split('|')[0]}=${r.status}`).join(' ')}`);
  return rows.length && !broken.length ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(await main(process.argv.slice(2)));
}
