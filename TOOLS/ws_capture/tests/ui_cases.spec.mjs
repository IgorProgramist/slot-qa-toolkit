import { expect, test } from '@playwright/test';
import { judgeBets, judgeSpam, spam, spinsOfFirstRound, walkBets } from '../ui_cases.mjs';

const LIMITS = { minBet: 0.1, maxBet: 2, step: 0.1, defaultBet: 0.5 };
const BETS = [0.1, 0.2, 0.3, 0.5, 1, 1.5, 2];

/** A bet panel like the game's: two buttons and the value as a button, the ends do nothing more. */
const panel = (bets, at) => `<button aria-label="Decrease bet">-</button><button id="v">Bet ${bets[at]} USD</button><button aria-label="Increase bet">+</button>
<script>const bets=${JSON.stringify(bets)}; let at=${at}; const v=document.getElementById('v');
const show=()=>v.textContent='Bet '+bets[at]+' USD';
document.querySelector('[aria-label="Decrease bet"]').onclick=()=>{at=Math.max(0,at-1);show();};
document.querySelector('[aria-label="Increase bet"]').onclick=()=>{at=Math.min(bets.length-1,at+1);show();};</script>`;

test('the walk reads the start bet, one step up and both ends', async ({ page }) => {
  await page.setContent(panel(BETS, 3));
  const walked = await walkBets(page.mainFrame(), { paceMs: 0, shot: async () => {} });
  expect(walked).toEqual({ first: 0.5, next: 1, lowest: 0.1, highest: 2, seen: BETS });
});

test('each limit case passes only on the value of the config', () => {
  const ok = judgeBets({ first: 0.5, next: 1, lowest: 0.1, highest: 2, seen: BETS }, LIMITS);
  expect(ok.map((r) => r.status)).toEqual(['pass', 'pass', 'pass']);
  expect(ok[0].case_key).toBe('bet_limits|initial_state betLimits.minBet; REL-1.3');
  const bad = judgeBets({ first: 1, next: 1.55, lowest: 0.2, highest: 3, seen: [0.2, 1, 1.55, 3] }, LIMITS);
  expect(bad.map((r) => r.status)).toEqual(['fail', 'fail', 'fail']);
  expect(bad[1].fact).toContain('3');
});

test('two clicks, Space and Enter are all sent to the Spin button and the keys', async ({ page }) => {
  await page.setContent('<button aria-label="Spin">s</button><script>window.got=[];const b=document.querySelector("button");'
    + 'b.addEventListener("click",()=>got.push("click"));addEventListener("keydown",(e)=>got.push(e.code));</script>');
  await spam(page, page.mainFrame(), { settleMs: 0 });
  const got = await page.evaluate(() => window.got);
  expect(got.filter((x) => x === 'click').length).toBeGreaterThanOrEqual(2);
  expect(got).toContain('Space');
  expect(got).toContain('Enter');
});

test('one spin request passes, two fail and none says nothing', () => {
  expect(judgeSpam(1)[0]).toMatchObject({ case_key: 'balance|REL-1.7', status: 'pass' });
  expect(judgeSpam(2)[0].status).toBe('fail');
  expect(judgeSpam(0)).toEqual([]);
});

// Seen live: a short round ended before the last key, and that key started the next round, as it should.
test('only the spins sent before the round finished count against the game', () => {
  const sent = (event) => JSON.stringify({ dir: 'out', payload: `42/slot,1["${event}",{}]` });
  expect(spinsOfFirstRound([sent('spin'), sent('round_finished'), sent('spin')].join('\n'))).toBe(1);
  expect(spinsOfFirstRound([sent('spin'), sent('spin'), sent('round_finished')].join('\n'))).toBe(2);
  expect(spinsOfFirstRound('')).toBe(0);
});
