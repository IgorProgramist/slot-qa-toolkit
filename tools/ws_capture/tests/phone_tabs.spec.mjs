import { expect, test } from '@playwright/test';
import { closeTestTabs, sweepPhone } from '../lib/phone_tabs.mjs';
import { main } from '../window_matrix.mjs';

const GAME = 'https://game.example/games/demo/play';
const SOCKETS = `Num RefCount Protocol Flags Type St Inode Path
0: 00000002 00000000 00010000 0001 01 1 @Terrace_devtools_remote
0: 00000002 00000000 00010000 0001 01 2 @playwright_1a2b-3c_devtools_remote
0: 00000002 00000000 00010000 0001 01 3 @webview_devtools_remote_999`;

// The phone as adb shows it: the sockets of /proc/net/unix and, behind Chrome's one, its list of ALL tabs, loaded or not.
// The answer comes in pieces and the connection stays open, as Chrome keeps it: only Content-Length says it is whole.
const fakeDevice = (tabs, asked = []) => ({
  shell: async (command) => Buffer.from(command === 'cat /proc/net/unix' ? SOCKETS : 'null'),
  open: async (socketName) => {
    const listeners = { data: [], close: [] };
    return {
      on: (name, listener) => listeners[name].push(listener),
      write: async (request) => {
        const route = String(request).split(' ')[1];
        asked.push(`${socketName} ${route}`);
        let body = 'Target is closing';
        if (route === '/json/list') body = JSON.stringify(tabs);
        else {
          const at = tabs.findIndex((tab) => route === `/json/close/${tab.id}`);
          if (at < 0) throw new Error(`closed a tab Chrome does not have: ${route}`);
          tabs.splice(at, 1);
        }
        const answer = Buffer.from(`HTTP/1.1 200 OK\r\nContent-Length: ${Buffer.byteLength(body)}\r\nContent-Type: application/json\r\n\r\n${body}`);
        setTimeout(() => {
          for (const piece of [answer.subarray(0, 20), answer.subarray(20)]) for (const listener of listeners.data) listener(piece);
        }, 1);
      },
      close: async () => {},
    };
  },
});

const fakePage = (url, open) => {
  const page = { url: () => url, close: async () => open.splice(open.indexOf(page), 1) };
  open.push(page);
  return page;
};

test('closes the test tabs Chrome never loaded, and leaves the tabs of the owner', async () => {
  const tabs = [
    { id: '1', type: 'page', url: GAME },
    { id: '2', type: 'page', url: 'about:blank' },
    { id: '3', type: 'page', url: 'https://mail.example.org/inbox' },
    { id: '4', type: 'page', url: 'chrome-native://newtab/' },
    { id: '5', type: 'page', url: 'https://game.example/games/other/play' },
  ];
  const asked = [];
  const said = [];
  const result = await closeTestTabs(fakeDevice(tabs, asked), null, { pageUrl: GAME, say: (line) => said.push(line) });
  expect(tabs.map((tab) => tab.id)).toEqual(['3']);
  expect(result).toEqual({ closed: 4, kept: 1 });
  expect(asked.every((line) => line.startsWith('localabstract:playwright_1a2b-3c_devtools_remote '))).toBe(true);
  expect(said.join()).toContain('closed 4');
});

test('closes the loaded pages of the run even when the phone cannot be asked for its list', async () => {
  const open = [];
  fakePage('about:blank', open);
  fakePage('http://127.0.0.1:5399/game', open);
  fakePage('https://mail.example.org/inbox', open);
  await closeTestTabs({}, { pages: () => [...open] }, { pageUrl: 'http://127.0.0.1:5399/game' });
  expect(open.map((page) => page.url())).toEqual(['https://mail.example.org/inbox']);
});

test('a phone that does not answer is said aloud and does not fail the run', async () => {
  const said = [];
  const device = { shell: async () => Buffer.from(SOCKETS), open: async () => { throw new Error('device offline'); } };
  await closeTestTabs(device, null, { pageUrl: GAME, say: (line) => said.push(line) });
  expect(said.join()).toContain('tabs left open: device offline');
  // A locked phone or a closed Chrome has no tab list at all: that may not read as "nothing to close".
  said.length = 0;
  await closeTestTabs({ shell: async () => Buffer.from(''), open: device.open }, null, { pageUrl: GAME, say: (line) => said.push(line) });
  expect(said.join()).toContain('tabs left open: Chrome shows no tab list');
});

// Seen on the S20: Chrome started by hand shows no tab list, only the Chrome that Playwright starts has one.
test('the sweep by hand starts Chrome itself and lets it go', async () => {
  const tabs = [{ id: '1', type: 'page', url: GAME }, { id: '2', type: 'page', url: 'https://mail.example.org/inbox' }];
  const device = fakeDevice(tabs);
  const shell = device.shell;
  let launched = false;
  let closed = false;
  device.shell = async (command) => (launched ? shell(command) : Buffer.from(''));
  device.launchBrowser = async () => { launched = true; return { pages: () => [], close: async () => { closed = true; } }; };
  expect(await sweepPhone(device, { pageUrl: GAME, say: () => {} })).toEqual({ closed: 1, kept: 1 });
  expect([launched, closed]).toEqual([true, true]);
});

// adb can hang without an error (a cable half out): the run must go on and let the phone go.
test('a phone that hangs is given up after the time limit', async () => {
  const never = () => new Promise(() => {});
  for (const device of [{ shell: never, open: never }, { shell: async () => Buffer.from(SOCKETS), open: never }]) {
    const said = [];
    await closeTestTabs(device, null, { pageUrl: GAME, say: (line) => said.push(line), timeoutMs: 200 });
    expect(said.join()).toContain('tabs left open: the phone did not answer');
  }
});

test('window_matrix on a phone closes its tabs even when the run breaks', async ({}, testInfo) => {
  const open = [];
  const phone = {
    ...fakeDevice([]),
    launchBrowser: async () => {
      fakePage('about:blank', open);
      return {
        pages: () => [...open],
        newPage: async () => { fakePage(GAME, open); throw new Error('the run broke here'); },
        close: async () => {},
      };
    },
    close: async () => {},
  };
  await expect(main(['--page-url', GAME, '--out', testInfo.outputPath('run'), '--android', 'portrait'],
    { androidApi: { devices: async () => [phone] } })).rejects.toThrow('the run broke here');
  expect(open).toEqual([]);
});
