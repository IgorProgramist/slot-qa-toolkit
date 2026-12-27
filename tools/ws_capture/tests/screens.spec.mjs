import { test, expect } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { menuButton, main, menuRow, opened, openDetails, openSections, sideways, spinsSent, storeButton } from '../screens.mjs';
import { textReport } from '../window_matrix.mjs';

// The player turns the phone while playing: the check runs sideways and the screen is put back, also when it fails.
test('the check runs at the size of a phone sideways with its bars, and the old size comes back', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 700 });
  const seen = [];
  await sideways(page, null, async () => seen.push(page.viewportSize()), 0);
  expect(seen).toEqual([{ width: 800, height: 265 }]);
  expect(page.viewportSize()).toEqual({ width: 390, height: 700 });
  await expect(sideways(page, null, async () => { throw new Error('no picture'); }, 0)).rejects.toThrow('no picture');
  expect(page.viewportSize()).toEqual({ width: 390, height: 700 });
});

test('full screen is left before the game is turned on the computer', async ({ page }) => {
  await page.setContent('<button onclick="document.documentElement.requestFullscreen()">full</button>');
  await page.locator('button').click();
  await expect.poll(() => page.evaluate(() => Boolean(document.fullscreenElement))).toBe(true);
  const seen = [];
  await sideways(page, null, async () => seen.push(page.viewportSize()), 0);
  expect(seen).toEqual([{ width: 800, height: 265 }]);
});

test('a real phone is turned and turned back', async ({ page }) => {
  const sent = [];
  const phone = { shell: async (command) => { sent.push(command); return Buffer.from(command.startsWith('settings get') ? '0' : ''); } };
  await sideways(page, phone, async () => sent.push('check'), 0);
  expect(sent.indexOf('settings put system user_rotation 1')).toBeLessThan(sent.indexOf('check'));
  expect(sent.lastIndexOf('settings put system user_rotation 0')).toBeGreaterThan(sent.indexOf('check'));
});

// What a player sees of a text, whatever language: cut by its box, pushed off the screen, or never filled in.
test('cut, off screen and unfilled texts are findings; scrolled and normal ones are not', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 600 });
  await page.setContent(`<style>p,div{margin:0;font:16px monospace}</style>
    <div style="width:80px;overflow:hidden;white-space:nowrap">Las ganancias se pagan</div>
    <div style="width:80px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">Las bonificaciones</div>
    <p style="position:absolute;left:330px;top:100px;white-space:nowrap">Jugar ahora mismo</p>
    <p>Win {amount} USD</p>
    <p>BONUS_BUY_TITLE</p>
    <div style="height:40px;overflow:auto"><p>one</p><p>two</p><p>three</p><p>four</p></div>
    <p style="visibility:hidden">{hidden}</p>
    <p>Wild pays for any symbol</p>
    <div style="position:absolute;width:1px;height:1px;overflow:hidden;white-space:nowrap">24,999.85 USD for screen readers</div>`);
  const rows = await textReport(page.mainFrame());
  expect(rows.map((r) => [r.kind, r.text])).toEqual([
    ['cut off', 'Las ganancias se pagan'],
    ['cut off', 'Las bonificaciones'],
    ['off screen', 'Jugar ahora mismo'],
    ['not filled in', 'Win {amount} USD'],
    ['not filled in', 'BONUS_BUY_TITLE'],
  ]);
});

// A paytable as the game draws it, in any language: its sections carry one class, the footer buttons another.
const PANEL = `<button>Spin</button>
<div role="dialog" aria-label="Tabla de pagos">
  <button class="sui-rules__summary" data-body="Wild paga por cualquier símbolo">Wild</button>
  <button class="sui-rules__summary" data-body="Tres monedas abren la bóveda">Coin Vault — Reglas</button>
  <button>10 USD</button>
  <div id="body"></div>
  <button class="sui-btn-secondary">Atrás</button><button class="sui-btn-primary">Cerrar</button>
</div>
<script>
  window.pressed = [];
  document.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => {
    window.pressed.push(b.textContent);
    if (b.dataset.body) document.querySelector('#body').textContent = b.dataset.body;
  }));
</script>`;

test('every section of the paytable is opened and its text is kept, nothing else is pressed', async ({ page }) => {
  await page.setContent(PANEL);
  const seen = [];
  const sections = await openSections(page.mainFrame(), async (name) => seen.push(name), 0);
  expect(await page.evaluate(() => window.pressed)).toEqual(['Wild', 'Coin Vault — Reglas']);
  expect(sections.map((s) => s.name)).toEqual(['Wild', 'Coin Vault — Reglas']);
  expect(sections[0].text).toContain('cualquier símbolo');
  expect(sections[1].text).toContain('la bóveda');
  expect(seen).toEqual(['Wild', 'Coin Vault — Reglas']);
});

// The store as the game draws it (live, 2026-12-25): a card has two sides, "i" on the front and "back" on the other one;
// both sides stay in the page and only the shown one takes taps.
const card = (name) => `<article data-card="${name}">
  <div class="sui-bonus__front"><button class="sui-bonus__info" data-say="${name}:i">i</button><button class="sui-bonus__buy">10 USD</button></div>
  <div class="sui-bonus__back" hidden><div class="sui-bonus__head"><button data-say="${name}:back">back</button></div><button class="sui-bonus__buy">10 USD</button></div>
</article>`;

test('each store card is turned to its details and back, and the price is never pressed', async ({ page }) => {
  await page.setContent(`<div role="dialog" aria-label="Tienda">${card('gift')}${card('vault')}</div><script>
    window.pressed = [];
    document.addEventListener('click', (e) => {
      const b = e.target.closest('button');
      window.pressed.push(b.dataset.say ?? b.textContent);
      if (!b.dataset.say) return;
      for (const side of b.closest('article').children) side.hidden = !side.hidden;
    });
  </script>`);
  const seen = [];
  await openDetails(page.mainFrame(), async (at) => seen.push(at), 0);
  expect(await page.evaluate(() => window.pressed)).toEqual(['gift:i', 'gift:back', 'vault:i', 'vault:back']);
  expect(seen).toEqual([0, 1]);
});

// Night run 2026-12-25: Minotaur has no free bets and Joker 777 no paytable, so a row is told by its icon, in every language.
const ICONS = { free_bets: '<rect x="3.5" y="8"></rect>', my_bets: '<path d="M9 6.5h11M9 12h11"></path>',
  paytable: '<rect x="2.5" y="6"></rect>', how_to_play: '<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3"></path>' };
const menuOf = (...names) => `<div class="sui-menu__row">Música</div>${names.map((n) => `<button class="sui-menu__row"><svg>${ICONS[n]}</svg>${n}</button>`).join('')}`;

test('a menu row is found by its icon, wherever it stands and whatever it is called', async ({ page }) => {
  await page.setContent(menuOf('free_bets', 'my_bets', 'paytable', 'how_to_play'));
  await expect(menuRow(page.mainFrame(), 'paytable')).toHaveText('paytable');
  await page.setContent(menuOf('my_bets', 'paytable', 'how_to_play'));
  await expect(menuRow(page.mainFrame(), 'paytable')).toHaveText('paytable');
  await expect(menuRow(page.mainFrame(), 'free_bets')).toHaveCount(0);
});

// Milk Runners draws the store button as a button, Joker Coin as another element with the same class.
test('the store button is found whatever element draws it', async ({ page }) => {
  await page.setContent('<div role="button" class="sui-buy sui-buy--plate" aria-label="Bonus Buy"><span class="sui-buy__label">STORE</span></div>');
  await expect(storeButton(page.mainFrame())).toHaveCount(1);
  await page.setContent('<button class="sui-buy">Buy bonus</button>');
  await expect(storeButton(page.mainFrame())).toHaveText('Buy bonus');
  // Joker Coin builds its own banner with another class (seen live 2026-12-25).
  await page.setContent('<button class="bonus-buy bonus-buy--banner" aria-label="Bonus Buy">STORE</button><img class="bonus-buy__fallback" alt="">');
  await expect(storeButton(page.mainFrame())).toHaveAttribute('aria-label', 'Bonus Buy');
});

// The walk may not bet: the run sends its one demo spin and nothing else (the Autoplay button bet on 2026-12-25).
test('the spin requests of a run are counted from its frames', async ({}, testInfo) => {
  const frames = testInfo.outputPath('frames.jsonl');
  const line = (dir, payload) => JSON.stringify({ seq: 0, dir, payload });
  writeFileSync(frames, [line('in', '0{"sid":"R"}'), line('out', '42/slot,1["spin",{"bet":"0.5"}]'),
    line('in', '43/slot,1[{"event":"spin"}]'), line('out', '42/slot,2["round_finished",{}]'), line('out', '42/slot,3["spin",{"bet":"0.5"}]'), ''].join('\n'));
  expect(spinsSent(frames)).toBe(2);
});

test('a place that did not open a window is an error, not a picture of the game', async ({ page }) => {
  await page.setContent('<p>game</p>');
  await expect(opened(page.mainFrame(), 'bet panel', 300)).rejects.toThrow('bet panel did not open');
  await page.setContent('<div role="dialog" aria-label="Bet">0.5</div>');
  await expect(opened(page.mainFrame(), 'bet panel', 300)).resolves.toBeUndefined();
});

test('a panel that is not on screen is said, not skipped in silence', async ({ page }) => {
  await page.setContent('<p>game</p>');
  await expect(openSections(page.mainFrame(), async () => {}, 0)).rejects.toThrow('no open window');
});

const ARGS = (out) => ['--page-url', 'http://127.0.0.1:1/', '--out', out];

// Another client took the demo: the walk photographed their warning, so the run is not a finished one.
test('a kicked run ends with exit 4, not as every place opened', async ({}, testInfo) => {
  const captureRun = async ({ outDir }) => {
    mkdirSync(outDir, { recursive: true });
    writeFileSync(path.join(outDir, 'frames.jsonl'), '');
    return { kicked: true };
  };
  expect(await main(ARGS(testInfo.outputPath('k')), { captureRun })).toBe(4);
});

test('a phone whose screen did not turn is not walked', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 800, height: 400 });
  const phone = { shell: async () => Buffer.from('null'), close: async () => {} };
  const captureRun = async ({ beforeClose }) => { await beforeClose(page); return {}; };
  expect(await main([...ARGS(testInfo.outputPath('t')), '--android', 'portrait'],
    { captureRun, androidApi: { devices: async () => [phone] } })).toBe(1);
});

// The joined spelling was taken as no flag at all: the emulation ran and stood there as the phone run.
test('--android=landscape is refused and never becomes a run on the computer', async ({}, testInfo) => {
  let ran = false;
  const captureRun = async () => { ran = true; return {}; };
  expect(await main([...ARGS(testInfo.outputPath('j')), '--android=landscape'], { captureRun })).toBe(2);
  expect(ran).toBe(false);
});

// BUG-14 shows only in the computer window: the walk can be given a size instead of the phone.
test('--viewport walks a window of that size, not the phone', async ({}, testInfo) => {
  let asked = null;
  const captureRun = async (options) => { asked = options; return { kicked: true }; };
  const run = async ({ outDir }) => { mkdirSync(outDir, { recursive: true }); writeFileSync(path.join(outDir, 'frames.jsonl'), ''); };
  await main([...ARGS(testInfo.outputPath('v')), '--viewport', '1920x1080'], { captureRun: async (o) => { await run(o); return captureRun(o); } });
  expect([asked.viewport, asked.device]).toEqual(['1920x1080', undefined]);
});

test('the menu is found by its icon: at a desktop width the last button of the screen is Autoplay', async ({ page }) => {
  const icon = (d) => `<svg viewBox="0 0 24 24"><path d="${d}"></path></svg>`;
  await page.setContent(`<button class="sui-icon-btn" aria-label="Menú">${icon('M5 7h14M5 12h14M5 17h14')}</button>
    <button class="sui-icon-btn" aria-label="Autoplay">${icon('M20 12a8 8 0 1 1-2.4-5.7')}</button>`);

  await expect(menuButton(page)).toHaveAttribute('aria-label', 'Menú');
  await expect(menuButton(page)).toHaveCount(1);
});
