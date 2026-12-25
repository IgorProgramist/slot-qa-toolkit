// The tabs a run leaves in the phone's Chrome. Chrome brings them back at the next start and every launch adds an empty
// one, and a tab brought back but not loaded is not among the pages Playwright sees: Chrome's own list is asked.
// Only tabs of the tested site and empty ones are closed, the other tabs belong to the owner of the phone.
//   node TOOLS/ws_capture/lib/phone_tabs.mjs     closes what earlier runs left (the phone unlocked)
import { pathToFileURL } from 'node:url';

const CHROME_SOCKET = /@((?:playwright_[\w-]+|chrome)_devtools_remote)\s*$/;
const EMPTY_TAB = /^(about:blank$|chrome(-native)?:\/\/newtab)/;

export function isTestTab(url, pageUrl) {
  if (EMPTY_TAB.test(url)) return true;
  return URL.canParse(url) && new URL(url).host === new URL(pageUrl).host;
}

// One HTTP request to Chrome through adb. Chrome keeps the connection, so Content-Length says where the answer ends.
// adb can hang without an error: every call to the phone gets a limit, so the run goes on and lets the phone go.
function within(promise, timeoutMs) {
  let timer;
  const limit = new Promise((resolve, reject) => { timer = setTimeout(() => reject(new Error(`the phone did not answer in ${timeoutMs} ms`)), timeoutMs); });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

async function ask(device, socketName, route, timeoutMs) {
  const socket = await within(device.open(`localabstract:${socketName}`), timeoutMs);
  try {
    return await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(`no answer to ${route}`)), timeoutMs);
      const settle = (done, value) => { clearTimeout(timer); done(value); };
      let got = Buffer.alloc(0);
      socket.on('data', (piece) => {
        got = Buffer.concat([got, piece]);
        const head = got.indexOf('\r\n\r\n');
        if (head < 0) return;
        const length = Number(/content-length: *(\d+)/i.exec(got.subarray(0, head).toString())?.[1]);
        if (got.length - head - 4 >= length) settle(resolve, got.subarray(head + 4, head + 4 + length).toString('utf8'));
      });
      socket.on('close', () => settle(reject, new Error(`the connection closed before the answer to ${route}`)));
      Promise.resolve(socket.write(Buffer.from(`GET ${route} HTTP/1.1\r\nHost: localhost\r\n\r\n`))).catch((error) => settle(reject, error));
    });
  } finally {
    await within(Promise.resolve(socket.close()), timeoutMs).catch(() => {});
  }
}

// Never throws: tabs that stay are said aloud, the result of the run stays what it was.
export async function closeTestTabs(device, context, { pageUrl, say = () => {}, timeoutMs = 5000 }) {
  let closed = 0;
  const kept = new Set();
  if (device.shell && device.open) {
    try {
      const lines = String(await within(device.shell('cat /proc/net/unix'), timeoutMs)).split('\n');
      const sockets = new Set(lines.map((line) => CHROME_SOCKET.exec(line)?.[1]).filter(Boolean));
      if (!sockets.size) throw new Error('Chrome shows no tab list (is the phone locked?)');
      for (const socketName of sockets) {
        const tabs = JSON.parse(await ask(device, socketName, '/json/list', timeoutMs)).filter((tab) => tab.type === 'page');
        for (const tab of tabs) {
          if (!isTestTab(tab.url, pageUrl)) { kept.add(tab.id); continue; }
          await ask(device, socketName, `/json/close/${tab.id}`, timeoutMs);
          closed += 1;
        }
      }
      say(`phone tabs: closed ${closed}, left ${kept.size} of other sites`);
    } catch (error) {
      say(`phone tabs left open: ${error.message.split('\n')[0]}`);
    }
  }
  for (const page of context?.pages() ?? []) if (isTestTab(page.url(), pageUrl)) await page.close().catch(() => {});
  return { closed, kept: kept.size };
}

// Only the Chrome that Playwright starts has a tab list on this phone, so the sweep by hand starts it itself.
export async function sweepPhone(device, { pageUrl = 'https://atata.games/', say = console.log } = {}) {
  const context = await device.launchBrowser();
  try {
    return await closeTestTabs(device, context, { pageUrl, say });
  } finally {
    await context.close().catch(() => {});
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { _android } = await import('playwright');
  const device = (await _android.devices())[0];
  if (!device) {
    console.error('NO_PHONE: no Android phone over adb');
    process.exitCode = 2;
  } else {
    let left = false;
    await sweepPhone(device, { say: (line) => { console.log(line); left ||= line.includes('left open'); } });
    await device.close();
    process.exitCode = left ? 1 : 0;
  }
}
