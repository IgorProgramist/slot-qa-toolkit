// Opens a game, presses the start windows, plays one demo spin and writes what the browser Console holds:
// errors and warnings, the game frame included. capture() keeps errors only, this keeps the warnings too.
//   node console_log.mjs --page-url <url> --out <folder> [--viewport 1920x1080 | --device 'Pixel 7'] [--lang en]
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { capture } from './capture.mjs';
import { redact } from './lib/redact.mjs';
import { sideways } from './screens.mjs';

const SESSION = /(session|token)=[^&\s"']+/gi;
const ORDER = { error: 0, warning: 1 };

/** One row per different message, errors first; `uncaught` are page exceptions that never reach console.*. */
export function summary(messages, uncaught = []) {
  const rows = new Map();
  const add = (type, raw) => {
    if (!(type in ORDER)) return;
    const text = redact(raw).replace(SESSION, '$1=[removed]').slice(0, 300);
    const key = `${type} ${text}`;
    rows.set(key, { type, count: (rows.get(key)?.count ?? 0) + 1, text });
  };
  for (const text of uncaught) add('error', text);
  for (const message of messages) add(message.type(), message.text());
  return [...rows.values()].sort((a, b) => ORDER[a.type] - ORDER[b.type]);
}

async function main(argv) {
  const value = (flag, fallback) => (argv.includes(flag) ? argv[argv.indexOf(flag) + 1] : fallback);
  const out = value('--out');
  const url = value('--page-url');
  if (!out || !url) {
    console.error('usage: node console_log.mjs --page-url <url> --out <folder> [--viewport WxH] [--lang en] [--turn]');
    return 2;
  }
  mkdirSync(out, { recursive: true });
  let rows = null;
  try {
    await capture({
      url, outDir: path.join(out, 'run'), spins: 1, waitForGate: true, gateTimeoutS: 120,
      ...(value('--device') ? { device: value('--device') } : { viewport: value('--viewport', '1920x1080') }), lang: value('--lang', 'en'),
      beforeClose: async (page) => {
        if (argv.includes('--turn')) await sideways(page, null, async () => {}); // on its side and back, in mid game
        const uncaught = (await page.pageErrors()).map((error) => `uncaught: ${error.message}`);
        rows = summary(await page.consoleMessages(), uncaught);
      },
    });
  } catch (error) {
    console.error(`capture failed (exit ${error.exitCode ?? 1}): ${error.message.split('\n')[0]}`);
    return error.exitCode ?? 1;
  }
  if (!rows) return 1;
  writeFileSync(path.join(out, 'console_all.json'), `${JSON.stringify(rows, null, 1)}\n`);
  console.log(`console: ${rows.filter((r) => r.type === 'error').length} errors, ${rows.filter((r) => r.type === 'warning').length} warnings`);
  return 0;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) process.exitCode = await main(process.argv.slice(2));
