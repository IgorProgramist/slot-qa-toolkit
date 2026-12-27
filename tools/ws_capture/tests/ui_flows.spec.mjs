import { expect, test } from '@playwright/test';
import { judgeAutoBuy, judgeAutoGamble, judgeHistory, judgeReload, judgeReplay, judgeResize, judgeSound, judgeTurbo, leaveReplay, onTop, openHistory, replayShown, roundsOf, soundState, unrun } from '../ui_flows.mjs';

const line = (dir, ts, payload) => JSON.stringify({ dir, ts, payload });
const spinOut = (ts, id) => line('out', ts, `42/slot,${id}["spin",{"bet":0.5,"ulid":"R${id}"}]`);
const spinIn = (ts, id, win, balance) => line('in', ts, `43/slot,${id}[{"event":"spin","data":{"ulid":"R${id}","bet":0.5,"stake":0.5,"win":${win},"player":{"balance":${balance}}}}]`);
const doneOut = (ts, id) => line('out', ts, `42/slot,${id}["round_finished",{"ulid":"R${id}"}]`);
// As the live server answers: round_finished carries no balance, a win shows in the balance of the NEXT spin.
const doneIn = (ts, id) => line('in', ts, `43/slot,${id}[{"event":"round_finished","status":true}]`);
const at = (s) => `2026-12-25T10:00:${s}Z`;
const FRAMES = [spinOut(at('01.000'), 1), spinIn(at('01.100'), 1, 1.5, 99.5), doneOut(at('04.000'), 1), doneIn(at('04.100'), 1),
  spinOut(at('05.000'), 2), spinIn(at('05.100'), 2, 0, 100.5), doneOut(at('06.000'), 2), doneIn(at('06.100'), 2)].join('\n');

test('a round is credited when the next spin shows its win; the last round is not yet known', () => {
  expect(roundsOf(FRAMES)).toEqual([
    { ulid: 'R1', bet: 0.5, stake: 0.5, win: 1.5, after: 99.5, final: 101, ms: 3000 },
    { ulid: 'R2', bet: 0.5, stake: 0.5, win: 0, after: 100.5, final: undefined, ms: 1000 },
  ]);
});

test('history passes only when every played round is there with the same stake and win', () => {
  const played = [{ ulid: 'R1', bet: 0.5, win: 1.5 }, { ulid: 'R2', bet: 0.5, win: 0 }];
  expect(judgeHistory(played, [...played].reverse(), 2)).toMatchObject({ case_key: 'history|REL-8.1; rules text', status: 'pass' });
  expect(judgeHistory(played, [{ ulid: 'R1', bet: 0.5, win: 1 }, played[1]], 2).status).toBe('fail');
  expect(judgeHistory(played, [played[0]], 1).status).toBe('fail');
  expect(judgeHistory([], [], 0)).toBeNull(); // nothing was played: no verdict
});

test('a button named Replay is not a replay on screen: its label stands outside any button', async ({ page }) => {
  await page.setContent('<button>Replay</button><div role="button">Replay</div>');
  expect(await replayShown(page.mainFrame())).toBe(false);
  await page.setContent('<button>Replay</button><span>Replay</span>');
  expect(await replayShown(page.mainFrame())).toBe(true);
});

test('a case that gave no verdict is written as not run with its reason, never dropped', () => {
  const rows = [{ case_key: 'turbo|REL-6.1', status: 'pass' }];
  expect(unrun(rows, 'turbo', 'timeout')).toEqual([]);
  expect(unrun(rows, 'reload', 'no Spin button')).toEqual([
    { case_key: 'reconnect|REL-8.5; rules text', status: 'not_run', fact: 'крок reload не дав вердикту: no Spin button', picture: 'reload' },
    { case_key: 'sound|REL-6.2', status: 'not_run', fact: 'крок reload не дав вердикту: no Spin button', picture: 'reload' },
  ]);
});

test('replay passes when it is shown and takes no money', () => {
  expect(judgeReplay({ shown: true, spins: 0, before: 100, after: 100 })).toMatchObject({ case_key: 'history|REL-8.3', status: 'pass' });
  expect(judgeReplay({ shown: true, spins: 1, before: 100, after: 99.5 }).status).toBe('fail');
  expect(judgeReplay({ shown: false, spins: 0, before: 100, after: 100 }).status).toBe('fail');
});

test('turbo passes when the money adds up and the round is shorter', () => {
  const normal = { stake: 0.5, win: 0, after: 101, final: 101, ms: 3000 };
  const turbo = { stake: 0.5, win: 0, after: 100.5, final: 100.5, ms: 1000 };
  expect(judgeTurbo({ ...normal, win: 1.5 }, turbo)).toBeNull(); // a win animation makes the two times incomparable
  expect(judgeTurbo(normal, turbo)).toMatchObject({ case_key: 'turbo|REL-6.1', status: 'pass' });
  expect(judgeTurbo(normal, { ...turbo, final: 101 }).status).toBe('fail');
  expect(judgeTurbo(turbo, normal).status).toBe('fail');
  expect(judgeTurbo(normal, undefined)).toBeNull();
  expect(judgeTurbo(normal, { ...turbo, final: undefined })).toBeNull();
});

test('the sound choice must be the same after a reload, and the button must have changed it', () => {
  expect(judgeSound({ first: 'off', chosen: 'on', reloaded: 'on' })).toMatchObject({ case_key: 'sound|REL-6.2', status: 'pass' });
  expect(judgeSound({ first: 'off', chosen: 'on', reloaded: 'off' }).status).toBe('fail');
  expect(judgeSound({ first: 'off', chosen: 'off', reloaded: 'off' })).toBeNull(); // the press changed nothing: not measured
  // the game asks again after a reload: the tool's own answer then sets the sound, so nothing kept can be measured
  expect(judgeSound({ first: 'off', chosen: 'on', reloaded: 'off', asked: true }).status).toBe('not_applicable');
});

test('after F5 the balance is the one of the only round; a demo that starts over is said, not passed', () => {
  const key = 'reconnect|REL-8.5; rules text';
  const round = { stake: 0.5, win: 1.5, after: 99.5 };
  expect(judgeReload({ requests: 1, round, start: 100, balance: 101 })).toMatchObject({ case_key: key, status: 'pass' });
  expect(judgeReload({ requests: 1, round, start: 100, balance: 100 }).status).toBe('not_applicable');
  expect(judgeReload({ requests: 2, round, start: 100, balance: 101 }).status).toBe('fail');
  expect(judgeReload({ requests: 1, round, start: 100, balance: 99 }).status).toBe('fail');
  expect(judgeReload({ requests: 0, round: undefined, start: 100, balance: 100 })).toBeNull();
});

test('a window resized during the spin must finish the round and keep its controls', () => {
  expect(judgeResize({ finished: true, hidden: [] })).toMatchObject({ case_key: 'layout|REL-10.4', status: 'pass' });
  expect(judgeResize({ finished: true, hidden: ['Spin'] }).status).toBe('fail');
  expect(judgeResize({ finished: false, hidden: [] }).status).toBe('fail');
});

test('history is opened through the menu and its rows are counted', async ({ page }) => {
  await page.setContent('<button id="m">Menu</button><div id="menu" hidden><button id="b">My bets</button></div>'
    + '<div role="dialog" aria-label="My bets" id="d" hidden><ul><li><button>Replay</button></li><li><button>Replay</button></li></ul></div>'
    + '<script>m.onclick=()=>menu.hidden=false;b.onclick=()=>d.hidden=false;</script>');
  expect(await openHistory(page.mainFrame(), { paceMs: 0 })).toBe(2);
});

test('the sound button says on or off by its own name', async ({ page }) => {
  await page.setContent('<button aria-pressed="true">Sound off</button>');
  expect(await soundState(page.mainFrame())).toBe('Sound off:true');
});

test('a Spin button under a start window is not ready to be pressed', async ({ page }) => {
  await page.setContent('<button aria-label="Spin" style="position:fixed;left:10px;top:10px;width:80px;height:40px">s</button>'
    + '<div id="w" style="position:fixed;inset:0;background:#000"></div>');
  const spin = page.getByRole('button', { name: 'Spin' });
  expect(await onTop(spin)).toBe(false);
  await page.evaluate(() => document.getElementById('w').remove());
  expect(await onTop(spin)).toBe(true);
});

test('autoplay offers no Gamble and credits the win; with no win there is nothing to judge', () => {
  const won = { win: 1.5, after: 99.5, final: 101 };
  const lost = { win: 0, after: 101, final: 101 };
  expect(judgeAutoGamble([lost, won], false)).toMatchObject({ case_key: 'autoplay|lang_en.json PT_INFO_AUTO', status: 'pass' });
  expect(judgeAutoGamble([won], true).status).toBe('fail');
  expect(judgeAutoGamble([{ ...won, final: 99.5 }], false).status).toBe('fail');
  expect(judgeAutoGamble([lost], false)).toBeNull();
  expect(judgeAutoGamble([{ ...won, final: undefined }], false)).toBeNull(); // no later spin: the credit was not seen
});

test('the bonus cannot be bought while autoplay runs', () => {
  expect(judgeAutoBuy({ present: true, open: false, control: true })).toMatchObject({ case_key: 'autoplay|lang_en.json PT_BUY_BODY', status: 'pass' });
  expect(judgeAutoBuy({ present: true, open: true, control: true }).status).toBe('fail');
  expect(judgeAutoBuy({ present: false, open: false, control: true })).toBeNull(); // the game has no store button to try
  // the same press must open the store without autoplay, or "it did not open" says nothing (a canvas button ignores a click)
  expect(judgeAutoBuy({ present: true, open: false, control: false })).toBeNull();
});

test('a replay that stays on screen is closed by its own cross, whatever it is called', async ({ page }) => {
  await page.setContent('<button aria-label="Spin" id="s" hidden>s</button><div id="r"><button>Replay again</button><button aria-label="Close replay" id="x">x</button></div>'
    + '<script>x.onclick=()=>{r.remove();s.hidden=false;};</script>');
  await leaveReplay(page.mainFrame(), { paceMs: 0 });
  expect(await page.getByRole('button', { name: 'Spin' }).isVisible()).toBe(true);
});
