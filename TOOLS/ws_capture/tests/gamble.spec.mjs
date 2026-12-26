import { expect, test } from '@playwright/test';
import { answersOf, creditOf, rowsOf, spinOnce, stepsOf } from '../gamble.mjs';

const line = (event, data) => JSON.stringify({ dir: 'in', ts: '2026-12-25T07:00:00Z', payload: `43/slot,1${JSON.stringify([{ event, data }])}` });
const spin = (id, balance, win) => line('spin', { win, player: { balance }, gamble: { cashoutId: id, maxAttempts: 3 } });
const cash = (id, balance, win) => line('gamble_cashout', { cashoutId: id, win, player: { balance } });
const pick = (id, result, win, attempt) => line('gamble_play', { cashoutId: id, result, win, attempt, maxAttempts: 3, player: { balance: 100 } });

test('a win is credited once when the server balance grows by exactly it', () => {
  const answers = answersOf([spin('a', 100, 1.5), cash('a', 101.5, 1.5)].join('\n'));
  expect(creditOf(answers, 'a')).toMatchObject({ status: 'pass' });
  expect(creditOf(answersOf([spin('a', 100, 1.5), cash('a', 103, 1.5)].join('\n')), 'a').status).toBe('fail');
  expect(creditOf(answersOf([spin('a', 100, 1.5), cash('a', 101.5, 1.5), cash('a', 103, 1.5)].join('\n')), 'a').status).toBe('fail');
  expect(creditOf(answersOf(spin('a', 100, 1.5)), 'a')).toBeNull();
});

test('a case that saw nothing is written as not run, not dropped', () => {
  const rows = rowsOf([], { collect: 'a', idle: 'b', closed: false }, (name) => name);
  expect(rows).toHaveLength(3);
  expect(rows.every((row) => row.status === 'not_run' && row.fact)).toBe(true);
});

test('a Spin that was not answered is never pressed again', async () => {
  let clicks = 0;
  await expect(spinOnce(async () => { clicks += 1; }, () => 0, async () => {})).rejects.toThrow('no answer');
  expect(clicks).toBe(1);
  let answers = 0;
  await spinOnce(async () => { answers += 1; }, () => answers, async () => {});
});

test('each pick doubles the win or takes it, and both must have been seen', () => {
  const good = [spin('a', 100, 0.4), pick('a', 'win', 0.8, 1), spin('b', 100, 1), pick('b', 'lose', 0, 1)];
  expect(stepsOf(answersOf(good.join('\n')))).toMatchObject({ status: 'pass' });
  expect(stepsOf(answersOf([spin('a', 100, 0.4), pick('a', 'win', 1.2, 1), spin('b', 100, 1), pick('b', 'lose', 0, 1)].join('\n'))).status).toBe('fail');
  expect(stepsOf(answersOf([spin('a', 100, 0.4), pick('a', 'win', 0.8, 4)].join('\n'))).status).toBe('fail');
  expect(stepsOf(answersOf([spin('a', 100, 0.4), pick('a', 'win', 0.8, 1)].join('\n')))).toBeNull();
});
