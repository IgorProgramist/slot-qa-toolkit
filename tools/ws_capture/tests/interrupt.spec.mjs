import { expect, test } from '@playwright/test';
import { judge, main, offsetOfTap, parseMoney, roundAfter, SCENARIOS, serverBalance, shownMatches } from '../interrupt.mjs';

test('the money a narrow screen shows is read with its own precision', () => {
  expect(parseMoney('24,999.95 USD')).toEqual({ value: 24999.95, unit: 0.01 });
  expect(parseMoney('24,999 USD')).toEqual({ value: 24999, unit: 0.01 });
  expect(parseMoney('25K USD')).toEqual({ value: 25000, unit: 1000 });
  expect(parseMoney('24.9K USD')).toEqual({ value: 24900, unit: 100 });
  expect(parseMoney('no money here')).toBe(null);
  expect(shownMatches('24,999.5 USD', 24999.5)).toBe(true);
  expect(shownMatches('24,999.5 USD', 25000)).toBe(false);
});

const line = (dir, payload) => JSON.stringify({ dir, payload });
const RECORD = [
  line('in', '43/slot,0[{"data":{"balance":25000.0}}]'),
  line('out', '42/slot,5["spin",{}]'),
  line('in', '43/slot,5[{"event":"spin","data":{"balance": "24999.5","totalWin":1.5}}]'),
  line('out', '42/slot,6["round_finished",{}]'),
  line('in', '43/slot,6[{"event":"round_finished"}]'),
];

test('a round counts only with its own answer and its end after the mark', () => {
  expect(roundAfter(RECORD.join('\n'), 1)).toEqual({ answered: true, finished: true, balance: 24999.5, win: 1.5 });
  // Nothing answered after the mark: the older balance must not stand in for this bet.
  expect(roundAfter([...RECORD, line('out', '42/slot,7["spin",{}]')].join('\n'), RECORD.length)).toEqual({ answered: false, finished: false, balance: null, win: 0 });
  expect(serverBalance(RECORD.join('\n'))).toBe(24999.5);
});

const ONE = { bets: 1, answered: true, finished: true, win: 0 };

test('one answered bet and the server balance on screen passes; anything else does not', () => {
  expect(judge({ ...ONE, shown: '24,999.5 USD', server: 24999.5 }).verdict).toBe('pass');
  // A win waiting in the gamble is on the screen and not yet with the server.
  expect(judge({ ...ONE, shown: '25,000 USD', server: 24998.5, win: 1.5 }).verdict).toBe('pass');
  expect(judge({ ...ONE, bets: 2, shown: '24,999 USD', server: 24999 })).toEqual({ verdict: 'fail', why: '2 bets from one action' });
  expect(judge({ ...ONE, shown: '25,000 USD', server: 24999.5 }).verdict).toBe('fail');
  expect(judge({ ...ONE, shown: '25K USD', server: 40000 }).verdict).toBe('fail');
  expect(judge({ ...ONE, shown: '', server: 24999.5 }).verdict).toBe('not observed');
  expect(judge({ ...ONE, answered: false, shown: '25,000 USD', server: null }).verdict).toBe('not observed');
  expect(judge({ ...ONE, finished: false, shown: '24,999.5 USD', server: 24999.5 }).verdict).toBe('not observed');
  expect(judge({ ...ONE, shown: '25K USD', server: 24998.65 })).toEqual({ verdict: 'pass', why: 'one bet; the screen rounds the balance (25K USD), checked only to that step' });
  expect(judge({ ...ONE, bets: 0, shown: '25,000 USD', server: 25000 }).verdict).toBe('not observed');
});

test('a calibration tap says where the page starts on the screen', () => {
  // Tapped at device pixel (540, 1200) with 3 device pixels per CSS pixel; the page saw it at CSS (180, 320).
  expect(offsetOfTap({ x: 540, y: 1200 }, { x: 180, y: 320 }, 3)).toEqual({ x: 0, y: 240 });
});

// The focused window follows the keys, as on the phone.
const phone = (said, { leaves = true } = {}) => {
  let focus = 'com.android.chrome';
  return {
    shell: async (command) => {
      said.push(command);
      if (command === 'input keyevent KEYCODE_HOME' && leaves) focus = 'com.sec.android.app.launcher';
      if (command.startsWith('am start')) focus = 'com.android.chrome';
      return Buffer.from(command.startsWith('dumpsys') ? `mCurrentFocus=Window{1 u0 ${focus}/Main}` : '');
    },
    close: async () => {},
  };
};
const ACTIONS = { spinPoint: { x: 540, y: 2000 }, spin: async () => {}, wait: async () => {} };

test('no phone scenario changes the network or a setting of the phone', async () => {
  const said = [];
  for (const run of Object.values(SCENARIOS)) await run(phone(said), ACTIONS);
  expect(Object.keys(SCENARIOS)).toEqual(['app_switch', 'double_tap', 'long_press']);
  expect(said.filter((command) => /svc|cmd (connectivity|wifi)|settings put|airplane/.test(command))).toEqual([]);
});

test('switching the app is checked: a game that never left the screen is not a pass', async () => {
  const said = [];
  await SCENARIOS.app_switch(phone(said), ACTIONS);
  expect(said.filter((command) => !command.startsWith('dumpsys'))).toEqual(['input keyevent KEYCODE_HOME', 'am start -n com.android.chrome/com.google.android.apps.chrome.Main']);
  await expect(SCENARIOS.app_switch(phone([], { leaves: false }), ACTIONS)).rejects.toThrow('did not leave the screen');
});

test('a double tap is two taps in one command and a long press holds the finger', async () => {
  const said = [];
  await SCENARIOS.double_tap(phone(said), ACTIONS);
  await SCENARIOS.long_press(phone(said), ACTIONS);
  expect(said).toEqual(['input tap 540 2000 && input tap 540 2000', 'input swipe 540 2000 540 2000 1500']);
});

const run = (testInfo, captureRun) => main(['--page-url', 'https://game.example/play', '--out', testInfo.outputPath('i')],
  { androidApi: { devices: async () => [phone([])] }, captureRun });

// Seen on the phone: without a spin of its own the capture left the sound window open and every tap went into it.
test('the capture is asked for one spin, so the start windows are passed', async ({}, testInfo) => {
  let asked = null;
  expect(await run(testInfo, async (options) => { asked = options; return {}; })).toBe(1); // no scenario ran: not a success
  expect(asked.spins).toBe(1);
});

test('a kicked session is not judged', async ({}, testInfo) => {
  expect(await run(testInfo, async () => ({ kicked: true }))).toBe(4);
});
