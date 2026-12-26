// S1 ws_capture: passive capture of the game WebSocket into frames.jsonl (contract format), redacted before the write.
// The start dialogs of the demo (cookies, 18+, language, sound, Play) are pressed by the tool (D-022); screenshots go to a temp
// folder that is deleted at the end unless `keepScreenshots` is set.
// Live pacing (D-021, D-023): at least 2 s between UI actions, at most 1000 requests PER RUN (D-031), stop at HTTP 429 (and at a 403 that is not an asset).
// Exit codes: 2 no URL or bad argument, 3 gate timeout, 4 kicked (force_disconnect), 5 HTTP stop or budget, 6 no initial_state, 7 no spin ACK, stall or a press that failed, 8 language not on the window,
// 9 no reconnect after a cut, 10 network lost, 12 double bet, 13 no bet.
import { _android, chromium, devices, firefox, webkit } from 'playwright';
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { frameLine } from './lib/frameline.mjs';
import { closeTestTabs } from './lib/phone_tabs.mjs';
import { addSeedDigest, redact, redactBytes } from './lib/redact.mjs';

// Nested iframes of the real game (lobby, then the game client): confirmed by the live run of 2026-12-21.
export const GATE_CHAIN = ["iframe[src*='spingogames.com']", "iframe[src*='cloudfront.net']"];

const STATIC_RESOURCE_TYPES = new Set(['image', 'font', 'media']);
// A game engine loads textures and sounds with fetch, so the file extension counts too.
const STATIC_EXTENSIONS = /\.(avif|webp|png|jpe?g|gif|svg|ico|woff2?|ttf|otf|mp3|ogg|wav|m4a|mp4|webm)$/i;
export const isStaticAsset = (response, pathname) => STATIC_RESOURCE_TYPES.has(response.request().resourceType()) || STATIC_EXTENSIONS.test(pathname);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
// Socket.IO event packets (`42/slot,["name",...]`): matched by the event name, so a text that only quotes it does not count.
const eventPacket = (name) => new RegExp(String.raw`^42(/[^,]*,)?\d*\["${name}"`);
const KICK = eventPacket('force_disconnect');
const SPIN_REQUEST = eventPacket('spin');
// A spin ACK that holds a bonus: its round_finished comes only after the whole bonus animation.
const BONUS_STEP = /"type":"[^"]*(freeSpin|hold|respin|bonus)/i;

// The game box of the demo hides an overflow (Temple of Minotaur: 413 px in a 360 px phone). No finger can scroll it, but
// focus() of the game on a button still sliding in does, and so does the scroll into view before a click of the driver:
// the whole game stood 53 px to the left (live, S20). A screen sized box with hidden overflow belongs at home.
const settleBoxes = () => {
  let moved = 0;
  for (const el of document.querySelectorAll('*')) {
    // Only the game's own screen: a small box may scroll itself (a ticker), and half a width or more is a page turn.
    if (el.clientWidth < innerWidth * 0.9 || el.clientHeight < innerHeight * 0.9 || !(el.scrollLeft > 0 && el.scrollLeft < el.clientWidth / 2)) continue;
    if (!/hidden|clip/.test(getComputedStyle(el).overflowX)) continue;
    moved = Math.round(el.scrollLeft);
    el.scrollLeft = 0;
  }
  return moved;
};

/** `locator.click` on a game that stands where the player sees it: its box is put back before and after the click. */
export async function clickInPlace(locator, options, say = () => {}) {
  const page = locator.page ? locator.page() : (await locator.ownerFrame()).page(); // a locator or an element handle
  const settle = async () => {
    const moved = await Promise.all(page.frames().map((frame) => frame.evaluate(settleBoxes).catch(() => 0)));
    if (moved.some(Boolean)) say(`the game box was scrolled by ${Math.max(...moved)} px: put back`);
  };
  await settle();
  try {
    await locator.click(options);
  } finally {
    await settle();
  }
}

export class CaptureError extends Error {
  constructor(code, message, exitCode) {
    super(`${code}: ${message}`);
    this.code = code;
    this.exitCode = exitCode;
  }
}

// Free spins started by hand in one run, retriggers included; past it a still screen is a STALL again.
const MAX_MANUAL_SPINS = 40;

/** A test run never opens the live demo or its game host: the guard of the Python path, for the tools themselves. */
export function liveUnderTest(url, env = process.env) {
  const underTest = ['TEST_WORKER_INDEX', 'NODE_TEST_CONTEXT', 'PYTEST_CURRENT_TEST'].some((name) => env[name] !== undefined);
  return underTest && /(^|\.)(atata\.games|spingogames\.com)$/i.test(new URL(url).hostname);
}

export async function capture({
  url,
  outDir,
  takeShot = (page, options) => page.screenshot(options), // tests pass one that fails
  headed = false,
  waitForGate = false,
  spins = 1,
  paceMs = 2000,
  gateTimeoutS = 120,
  maxRequestsPerRun = 1000,
  frameChain = null,
  socketFilter = '/socket.io/',
  spinName = 'Spin',
  actionTimeoutMs = 15000,
  ariaSnapshot = false,
  splashButtonName = 'Play',
  humanTimeoutS = null,
  ariaIntervalMs = 10000,
  observeS = 0,
  autoDialogs = true,
  lang = 'en',
  langWaitMs = 3000,
  keepScreenshots = false,
  device = null,
  press = [],
  exactPress = false,
  // One button clicked twice, to count the bets it sends: the only run where a second bet is the test itself.
  doubleClick = null,
  viewport = null,
  video = null,
  bonusWaitS = 600,
  stallS = 90,
  // Only for a slot known to need it: a picture-only bonus animation also looks still to the tool.
  manualSpins = false,
  manualAfterS = 6,
  heartbeatS = 15,
  reconnectWaitS = 30,
  dropAfterSpinMs,
  browserName = 'chromium',
  android = false,
  androidApi = _android,
  secondWindow = false,
  secondWindowWaitS = 20,
  // A step of the caller on the open game, after the run (screens.mjs walks the menus there).
  beforeClose = null,
  // A debugging proxy (Charles): all traffic goes through it, its certificate is accepted in this run only.
  proxy = null,
  log = (line) => console.error(line),
}) {
  if (!url) throw new CaptureError('NO_URL', 'the game URL is empty (set ATATA_GAME_URL or pass --page-url)', 2);
  // A phone is a Chromium emulation of its size, touch and user agent, not that phone's own browser.
  const engine = { chromium, firefox, webkit, msedge: chromium }[browserName];
  if (!engine) throw new CaptureError('BAD_ARG', `--browser is chromium, firefox, webkit or msedge, got ${browserName}`, 2);
  if (device && !devices[device]) throw new CaptureError('BAD_ARG', `unknown device ${device}`, 2);
  const size = viewport === null ? null : /^(\d+)x(\d+)$/.exec(viewport);
  if (viewport !== null && !size) throw new CaptureError('BAD_ARG', `--viewport is <width>x<height>, got ${viewport}`, 2);
  // A real phone over adb: its own Chrome, its own screen.
  if (android && proxy) throw new CaptureError('BAD_ARG', '--proxy is for the browsers of this computer: the phone keeps its own network', 2);
  if (android && (device || size || headed || video || browserName !== 'chromium')) throw new CaptureError('BAD_ARG', '--android takes the phone as it is: no --device, --viewport, --headed, --video or --browser', 2);
  if (device && size) throw new CaptureError('BAD_ARG', '--viewport cannot be used with --device: the phone has its own size', 2);
  // what a person can watch is always full screen. A fixed size is for the invisible test browser only.
  const fromOut = video ? path.relative(path.resolve(outDir), path.resolve(video)) : '';
  if (video && !(fromOut === '..' || fromOut.startsWith(`..${path.sep}`) || path.isAbsolute(fromOut))) throw new CaptureError('BAD_ARG', '--video must be outside the evidence folder: a video cannot be checked for secrets', 2);
  if (url && liveUnderTest(url)) throw new CaptureError('BAD_ARG', 'a test run does not open the live demo', 2);
  if (headed && size) throw new CaptureError('BAD_ARG', '--viewport cannot be used with --headed: the window is always full screen', 2);
  if (dropAfterSpinMs !== undefined && spins <= 0 && press.length === 0) throw new CaptureError('BAD_ARG', '--drop-after-spin needs a bet to cut after: give --spins or --press', 2);
  if (secondWindow && observeS > 0) throw new CaptureError('BAD_ARG', '--second-window cannot be used with --observe-s: the check would be skipped', 2);
  if (press.length > 0 && spins > 0) throw new CaptureError('BAD_ARG', '--press and --spins cannot be combined: a late bought spin could be followed by a second bet', 2);
  if (doubleClick !== null && (spins > 0 || dropAfterSpinMs !== undefined)) throw new CaptureError('BAD_ARG', '--double cannot be combined with --spins or --drop-after-spin: its two clicks are the only bets of the run', 2);
  if (press.some((name) => name.startsWith('see:') && !name.slice(4).trim())) throw new CaptureError('BAD_ARG', 'see: needs a text', 2);
  const badPoint = press.find((name) => name.startsWith('@') && !/^@\d+,\d+$/.test(name));
  if (badPoint) throw new CaptureError('BAD_ARG', `a point to press is @x,y, got ${badPoint}`, 2);
  // A capture that reached the game is evidence: a second run takes its own folder.
  const earlier = path.join(outDir, 'frames.jsonl');
  if (existsSync(earlier) && /\\"initial_state\\"/.test(readFileSync(earlier, 'utf8'))) throw new CaptureError('BAD_ARG', `${outDir} already holds a capture: pass a new --out`, 2);
  mkdirSync(outDir, { recursive: true });
  // Files of an earlier run in the same folder would pass for this run's evidence: remove them first.
  for (const stale of ['diagnostics.txt', 'diagnostics.png', 'http_errors.txt', 'aria_snapshot.txt', 'report.html', 'console.txt', 'reconnect.json', 'translations.txt', 'double.json']) rmSync(path.join(outDir, stale), { force: true });
  rmSync(path.join(outDir, 'screenshots'), { recursive: true, force: true }); // old PNGs would be hashed as this run's evidence
  const framesPath = path.join(outDir, 'frames.jsonl');
  writeFileSync(framesPath, '');
  const chain = frameChain ?? (waitForGate ? GATE_CHAIN : []);
  const humanMs = (humanTimeoutS ?? (waitForGate ? 300 : actionTimeoutMs / 1000)) * 1000;
  // A window still over Spin: only a person can close what the tool cannot, and a run without a window has nobody.
  const spinWaitMs = headed || humanTimeoutS !== null ? humanMs : Math.min(humanMs, 4 * actionTimeoutMs);
  let tempScreenshotsDir; // made once the browser runs: a launch that fails leaves nothing behind

  const frames = [];
  const waiters = new Set();
  const notify = () => [...waiters].forEach((check) => check());
  const startedAt = Date.now();
  const steps = [];
  const elapsed = () => Math.round((Date.now() - startedAt) / 1000);
  // Every step is said with its time, so a watcher sees at once where a run stands.
  const step = (name) => {
    steps.push({ name, at: elapsed() });
    log(`[+${elapsed()} s] step: ${name}`);
  };
  // A wait longer than a moment says so: a run stuck at a window must never look like a run at work.
  const withBeat = async (what, waited) => {
    const began = Date.now();
    const beat = setInterval(() => log(`[+${elapsed()} s] waiting: ${what} ${Math.round((Date.now() - began) / 1000)} s`), heartbeatS * 1000);
    try {
      return await waited;
    } finally {
      clearInterval(beat);
    }
  };
  const until = (predicate, ms, onTimeout) =>
    new Promise((resolve, reject) => {
      const check = () => {
        if (predicate()) {
          clearTimeout(timer);
          waiters.delete(check);
          resolve();
        }
      };
      const timer = setTimeout(() => {
        waiters.delete(check);
        reject(onTimeout());
      }, ms);
      waiters.add(check);
      check();
    });

  const httpErrors = [];
  const pressed = [];
  const keptScreenshots = [];
  const shotFiles = [];
  let kicked = false;
  let kickedAtStart = false;
  let stopError = null;
  let spinsDone = 0;
  let spinAttempts = 0;
  let driving = false;
  let requests = 0;
  let windowSize = null; // [page width, screen width] of a visible window
  let videoPath = null;
  const budget = () => {
    requests += 1;
    if (requests > maxRequestsPerRun && !stopError) {
      stopError = new CaptureError('BUDGET', `more than ${maxRequestsPerRun} requests in this run`, 5);
      notify();
    }
  };
  const isAck = (frame, event) => frame.dir === 'in' && frame.payload.startsWith('43') && frame.payload.includes(`"event":"${event}"`);
  const count = (event) => frames.filter((f) => isAck(f, event)).length;
  const spinRequests = () => frames.filter((f) => f.dir === 'out' && SPIN_REQUEST.test(f.payload)).length;
  const result = () => ({ framesPath, screenshots: keptScreenshots, kicked, httpErrors, pressed, spinAttempts, tempScreenshotsDir, requests, window: windowSize, video: videoPath, reconnected, roundOpenAtCut, browser: browserLabel, secondWindow: second, steps });
  let reconnected; // undefined when no cut was asked
  let roundOpenAtCut = null; // null: no cut was made
  let second = null; // what a second window of the same session did to this one
  let kickedAt = 0;
  const routes = [];

  // A visible window is maximised and uses the whole window as the viewport (the default 1280x720 cut the game's buttons off).
  step('opening the browser');
  // Without a window Chromium draws WebGL in software and a canvas game stops answering clicks (live, iPhone profile).
  const gpuArgs = !headed && process.platform === 'win32' ? ['--enable-gpu', '--use-angle=d3d11', '--ignore-gpu-blocklist'] : [];
  const chromiumArgs = ['--disable-features=Translate,TranslateUI', ...(headed ? ['--start-maximized'] : gpuArgs)];
  const phone = android ? (await androidApi.devices())[0] : null;
  if (android && !phone) throw new CaptureError('NO_PHONE', 'no Android phone over adb: USB debugging on, the cable in, the question on the screen answered', 2);
  const browser = phone ? null : await engine.launch({ headless: !headed, ...(proxy ? { proxy: { server: proxy } } : {}), ...(browserName === 'msedge' ? { channel: 'msedge' } : {}), ...(engine === chromium ? { args: chromiumArgs } : {}) });
  const browserLabel = phone ? `android ${phone.model()}` : `${browserName} ${browser.version()}`;
  tempScreenshotsDir = mkdtempSync(path.join(os.tmpdir(), 'ws_capture_'));
  let phoneContext = null;
  let driver = Promise.resolve();
  let snapshotWriter = Promise.resolve();
  let diagnose = async () => {};
  const pageErrors = []; // what the page itself complained about: console.txt of every run, diagnostics of a failed one
  try {
    // Firefox has no mobile mode: the profile keeps its size, touch and user agent.
    const profile = device && browserName === 'firefox' ? (({ isMobile, ...rest }) => rest)(devices[device]) : devices[device];
    const context = device ? profile : size ? { viewport: { width: Number(size[1]), height: Number(size[2]) } } : headed ? { viewport: null } : {};
    const recording = video ? { recordVideo: { dir: path.resolve(video), size: { width: 1280, height: 800 } } } : {};
    phoneContext = phone ? await phone.launchBrowser() : null;
    // The phone's Chrome opens with one tab of its own: that one is used, and every tab is closed at the end.
    const page = phoneContext?.pages()[0] ?? await (phoneContext ?? await browser.newContext({ ...context, ...recording, ...(proxy ? { ignoreHTTPSErrors: true } : {}) })).newPage();
    if (video) videoPath = await page.video().path(); // the file is complete once the browser is closed
    if (headed && !device && engine !== chromium) {
      // No window control outside Chromium: the page is given the whole screen instead.
      const screen = await page.evaluate(() => ({ width: window.screen.availWidth, height: window.screen.availHeight }));
      await page.setViewportSize(screen);
    } else if (headed && !device) {
      // --start-maximized alone can leave a small window: ask the browser itself.
      const session = await page.context().newCDPSession(page);
      const { windowId } = await session.send('Browser.getWindowForTarget');
      await session.send('Browser.setWindowBounds', { windowId, bounds: { windowState: 'maximized' } });
      await sleep(500);
      windowSize = await page.evaluate(() => [window.innerWidth, window.screen.availWidth]);
    }
    const shot = async (name) => {
      const file = path.join(tempScreenshotsDir, `${String(shotFiles.length).padStart(2, '0')}_${name}.png`);
      try {
        await takeShot(page, { path: file, scale: 'css' });
      } catch (error) {
        // A picture is not worth a run (headless Chromium refuses one now and then): say it and go on.
        const line = `screenshot not taken: ${name}: ${error.message.split('\n')[0]}`;
        step(line);
        noteError(line);
        return;
      }
      shotFiles.push(file);
    };

    page.context().on('request', budget); // every window of the run, a second one too
    const failedClicks = new Map(); // start window label -> why its last click did not happen
    // Redacted BEFORE the cut: a secret cut in half no longer matches the redaction.
    const noteError = (line) => { if (pageErrors.length < 100) pageErrors.push(redact(line).slice(0, 300)); };
    page.context().on('weberror', (web) => noteError(`uncaught: ${web.error().message}`));
    page.context().on('console', (message) => { if (message.type() === 'error') noteError(`console: ${message.text()}`); });
    page.context().on('response', (response) => {
      const status = response.status();
      const address = new URL(response.url());
      const where = redact(`${status} ${address.host}${address.pathname}`); // the query is never written (it may hold a session)
      // Where this slot keeps its language files: the proofreading tool reads them from there.
      if (/\/translations\/lang_[a-z-]+\.json$/i.test(address.pathname)) appendFileSync(path.join(outDir, 'translations.txt'), `${where}\n`);
      if (status < 400) return;
      const missingFile = status === 403 && (isStaticAsset(response, address.pathname) || /\/translations\/lang_[a-z-]+\.json$/i.test(address.pathname));
      // A 403 on an image, font or media file is a missing asset, not a rate limit. Any other error status except 403 and 429
      // is a bug candidate too: both are recorded and the run goes on.
      if (missingFile || (status !== 403 && status !== 429)) {
        httpErrors.push(where);
        appendFileSync(path.join(outDir, 'http_errors.txt'), `${where}\n`);
        return;
      }
      if (!stopError) {
        stopError = new CaptureError('HTTP_STOP', `HTTP ${where} (query not shown)`, 5);
        notify();
      }
    });
    // setOffline keeps an open WebSocket in Chromium, so the cut for a reconnect test closes the routed socket itself.
    if (dropAfterSpinMs !== undefined) {
      await page.routeWebSocket((url) => url.href.includes(socketFilter), (ws) => routes.push({ ws, server: ws.connectToServer() }));
    }
    // Registered BEFORE goto: only sockets opened after this point are seen.
    page.on('websocket', (socket) => {
      if (!socket.url().includes(socketFilter)) return;
      const openedAt = Date.now();
      const record = (dir, payload) => {
        const body = Buffer.isBuffer(payload) ? redactBytes(payload) : payload;
        const line = redact(addSeedDigest(frameLine({ seq: frames.length, ts: new Date().toISOString(), dir, url: socket.url(), payload: body })));
        appendFileSync(framesPath, `${line}\n`);
        frames.push(JSON.parse(line));
        if (dir === 'out' && typeof payload === 'string' && SPIN_REQUEST.test(payload)) step('spin sent');
        if (isAck(frames.at(-1), 'spin')) step('spin answered');
        if (isAck(frames.at(-1), 'round_finished')) step('round finished');
        if (dir === 'in' && typeof payload === 'string' && KICK.test(payload)) {
          kicked = true;
          kickedAt = Date.now();
          kickedAtStart = spinsDone === 0 && Date.now() - openedAt < 5000;
        }
        notify();
      };
      socket.on('framesent', (event) => record('out', event.payload));
      socket.on('framereceived', (event) => record('in', event.payload));
    });

    // One scope per level: the page, then every nested game frame. A dialog of the page can cover the game frame, and the hit
    // test inside a frame does not see it, so dialogs are looked for on every level.
    const levelScopes = Array.from({ length: chain.length + 1 }, (_, level) => chain.slice(0, level).reduce((scope, selector) => scope.frameLocator(selector), page));
    const root = levelScopes[chain.length];
    // When a run fails at the gate or at the Spin step, leave what is needed to see why: what was pressed, the aria tree of every
    // level and one screenshot (the tree and the URL are redacted).
    diagnose = async () => {
      log('writing diagnostics');
      const parts = [`pressed: ${JSON.stringify(pressed)}`, `url: ${page.url()}`];
      for (let level = 0; level < levelScopes.length; level += 1) {
        const tree = await levelScopes[level].locator('body').ariaSnapshot({ timeout: 3000 }).catch((error) => `(no snapshot: ${error.message.split('\n')[0]})`);
        parts.push(`## level ${level}\n${tree}`);
      }
      parts.push(`## frames\n${page.frames().map((f) => f.url()).join('\n')}`);
      parts.push(`## page errors\n${pageErrors.join('\n') || '(none)'}`);
      // An element's attributes may hold anything, so only its class is kept.
      const safe = (why) => redact(why).replace(/\s(?!class=)[\w-]+="[^"]*"/g, '').slice(0, 300);
      parts.push(`## window clicks that failed\n${[...failedClicks].map(([label, why]) => `${label}: ${safe(why)}`).join('\n') || '(none)'}`);
      writeFileSync(path.join(outDir, 'diagnostics.txt'), redact(parts.join('\n\n')) + '\n');
      await page.screenshot({ path: path.join(outDir, 'diagnostics.png'), scale: 'css' }).catch(() => {});
    };
    // The real language window is dialog 'Launch settings' whose heading says 'Choose game language' (seen in the live diagnostics).
    const langCode = String(lang).replace(/[^a-z-]/gi, '').toLowerCase();
    const languageDialog = (s) => s.getByRole('dialog').filter({ has: s.getByRole('heading', { name: /language/i }) });
    // Recorded live: es. The others are the usual words; an unknown one ends in diagnostics, not in a guess.
    const PLAY_WORDS = { es: 'Jugar', pt: 'Jogar', uk: 'Грати', ru: 'Играть', hy: 'Խաղալ', ka: 'ითამაშეთ|თამაში', he: 'לשחק|שחק' };
    // The intro of the GLIFO slots says "start" in the game's language (seen 2026-12-25).
    const START_WORDS = /^(START|СТАРТ|ՍԿՍԵԼ|დაწყება|להתחיל)$/i;
    const RULES = [
      { label: 'cookies: Reject', find: (s) => s.getByRole('region', { name: /cookie/i }).getByRole('button', { name: /^reject$/i }) },
      { label: 'age gate: 18+', find: (s) => s.getByRole('dialog').getByRole('button', { name: /\b18\b/ }) },
      { label: `language: ${langCode}`, find: (s) => languageDialog(s).getByRole('button', { name: new RegExp(`^${langCode}\\b`, 'i') }) },
      // The row that names the current language ("en English en") opens the list of all of them.
      { label: 'language: list', find: (s) => languageDialog(s).getByRole('button', { name: /^([a-z]{2}) .+ \1$/i }) },
      { label: 'language: Apply', find: (s) => languageDialog(s).getByRole('button', { name: /^apply$/i }) },
      // In other languages the window has no "sound" in its name; it is the one with the voice host switch.
      { label: 'sound: No', find: (s) => s.getByRole('dialog', { name: /sound/i }).getByRole('button', { name: /^no$/i })
        .or(s.getByRole('dialog').filter({ has: s.getByRole('switch') }).getByRole('button', { name: /^(no|não|ні|нет|ոչ|არა|לא)$/i })) },
      { label: 'Play', find: (s) => s.getByRole('button', { name: splashButtonName, exact: true })
        // Whole word, any case: GLIFO writes it in capitals.
        .or(s.getByRole('button', { name: new RegExp(`^(${PLAY_WORDS[langCode] ?? splashButtonName})$`, 'i') })) },
      { label: 'intro: START', find: (s) => s.getByRole('dialog').getByRole('button', { name: START_WORDS }) },
    ];
    const done = new Set();
    // A bonus opens its own windows, some named like the start screen (Milk Runners: "Play"); they are pressed every time.
    const BONUS_WINDOWS = new Set(['Play', 'intro: START']);
    const pressedAt = new Map();
    const pressCount = new Map();
    let bonusRunning = false;
    let languageDialogSeenAt = 0;
    // Presses the known start dialogs, in whatever order the game shows them, until told to stop. Cookies: the privacy-preserving
    // choice (Reject). The 18+ gate and the other dialogs belong to the play-money demo (D-022).
    const startDriver = () => {
      driving = autoDialogs && observeS <= 0;
      driver = (async () => {
        while (driving) {
          // The language window is open but has no button for the wanted language: stop with a named error instead of hanging.
          for (const scope of levelScopes) {
            try {
              if (await languageDialog(scope).first().isVisible()) {
                languageDialogSeenAt ||= Date.now();
                // The full list says "Loading game settings" before it has any language: the wait starts when it is filled.
                if (await languageDialog(scope).first().getByText(/^loading/i).first().isVisible()) languageDialogSeenAt = Date.now();
                const chip = languageDialog(scope).getByRole('button', { name: new RegExp(`^${langCode}\\b`, 'i') }).first();
                if (!done.has(`language: ${langCode}`) && !(await chip.isVisible()) && Date.now() - languageDialogSeenAt > langWaitMs && !stopError) {
                  stopError = new CaptureError('LANG_NOT_FOUND', `the language window has no button for "${langCode}"`, 8);
                  notify();
                }
              }
            } catch {
              // frame not there
            }
          }
          for (const rule of RULES) {
            const since = Date.now() - (pressedAt.get(rule.label) ?? 0);
            // A window still on the screen did not hear the click (a page not ready yet, seen in WebKit).
            const again = (bonusRunning && BONUS_WINDOWS.has(rule.label) && since > 3000) || (since > 5000 && (pressCount.get(rule.label) ?? 0) < 3);
            if (done.has(rule.label) && !again) continue;
            // Apply closes the window: pressed before a late chip of the asked language, the run would be in English.
            if (rule.label === 'language: Apply' && !done.has(`language: ${langCode}`)) continue;
            // Only when the asked chip is missing for a while: a chip may simply draw late.
            if (rule.label === 'language: list' && (done.has(`language: ${langCode}`) || !languageDialogSeenAt || Date.now() - languageDialogSeenAt < 1000)) continue;
            for (const scope of levelScopes) {
              try {
                const button = rule.find(scope).first();
                if (!(await button.isVisible()) || !(await button.isEnabled())) continue;
                if (paceMs > 0) await sleep(paceMs);
                if (!driving || stopError) return; // a stop (429) or the end of the run must not be followed by another click
                await clickInPlace(button, { timeout: 1500 }, step).catch((error) => {
                  // Kept for the diagnostics: a window that never takes its click would otherwise say nothing.
                  const lines = error.message.split('\n').map((line) => line.trim()).filter(Boolean);
                  failedClicks.set(rule.label, lines.find((line) => /intercepts|outside|not stable|not visible|not enabled/.test(line)) ?? lines.slice(-4).join(' | '));
                  throw error;
                });
                failedClicks.delete(rule.label);
                budget();
                done.add(rule.label);
                pressedAt.set(rule.label, Date.now());
                pressCount.set(rule.label, (pressCount.get(rule.label) ?? 0) + 1);
                pressed.push(rule.label);
                step(`window: ${rule.label}`);
                if (rule.label === 'language: list') languageDialogSeenAt = Date.now(); // the wait for the chip starts again
                await shot(rule.label.replace(/\W+/g, '_'));
                break;
              } catch {
                // not there yet, or gone while clicking
              }
            }
          }
          await sleep(250);
        }
      })();
    };
    const openDialogs = async () => {
      const names = [];
      for (const scope of levelScopes) {
        const dialogs = scope.getByRole('dialog');
        const n = await dialogs.count().catch(() => 0);
        for (let i = 0; i < n; i += 1) names.push((await dialogs.nth(i).getAttribute('aria-label', { timeout: 1000 }).catch(() => null)) || 'dialog');
        if (await scope.getByRole('region', { name: /cookie/i }).count().catch(() => 0)) names.push('cookie consent');
      }
      return names;
    };
    const waitForClearScreen = async (limitMs) => {
      const started = Date.now();
      let told = false;
      while (Date.now() - started < limitMs && !kicked && !stopError) {
        const open = await openDialogs();
        if (open.length === 0) return;
        if (!told) {
          log(`A dialog is open (${open.join(', ')}); waiting for it to close (a person may press it).`);
          told = true;
        }
        await sleep(300);
      }
    };

    await page.goto(url);
    await shot('opened');
    if (observeS <= 0) {
      log(waitForGate ? `Opened the slot page: the tool presses cookies (Reject), 18+, language and sound options and Play (waiting up to ${gateTimeoutS} s).` : 'Opened the page: the tool presses the start dialogs (cookies, 18+, language, sound, Play) when they appear.');
      startDriver();
    }
    const gateMs = (waitForGate ? gateTimeoutS : Math.min(gateTimeoutS, 30)) * 1000;
    try {
      await withBeat('game open', until(
        () => stopError || kicked || count('initial_state') > 0,
        gateMs,
        () => (waitForGate ? new CaptureError('GATE_TIMEOUT', `the game did not open within ${gateTimeoutS} s (start dialogs not passed)`, 3) : new CaptureError('NO_INITIAL_STATE', 'no initial_state ACK captured', 6)),
      ));
    } catch (error) {
      if (error.code === 'GATE_TIMEOUT' && pressed.length > 0 && (await openDialogs()).length === 0) {
        throw new CaptureError('NO_INITIAL_STATE', `the start dialogs were passed but no initial_state ACK came within ${gateTimeoutS} s`, 6);
      }
      throw error;
    }
    step('game open');
    if (stopError) throw stopError;
    if (kickedAtStart) throw new CaptureError('KICKED_AT_START', 'force_disconnect right after connect: another client holds the session', 4);
    await shot('initial_state');

    if (ariaSnapshot) {
      // Evidence for the locators: the accessibility tree of the page and of every nested game frame, read only.
      const parts = [];
      for (let level = 0; level < levelScopes.length; level += 1) {
        const tree = await levelScopes[level].locator('body').ariaSnapshot({ timeout: actionTimeoutMs }).catch((error) => `(no snapshot: ${error.message.split('\n')[0]})`);
        parts.push(`## level ${level}\n${tree}`);
      }
      parts.push(`## frames\n${page.frames().map((f) => f.url()).join('\n')}`);
      writeFileSync(path.join(outDir, 'aria_snapshot.txt'), redact(parts.join('\n\n')) + '\n');
    }
    if (observeS > 0) {
      // Observe mode: press NOTHING. The person plays by hand; frames are recorded and the accessibility tree of every level is
      // written every interval, so the names of the dialogs are on record.
      log(`Observing for ${observeS} s: play by hand. Nothing is pressed by the tool.`);
      const startedObserving = Date.now();
      while (Date.now() - startedObserving < observeS * 1000 && !kicked && !stopError) {
        if (ariaSnapshot) {
          const seconds = Math.round((Date.now() - startedObserving) / 1000);
          for (let level = 0; level < levelScopes.length; level += 1) {
            const tree = await levelScopes[level].locator('body').ariaSnapshot({ timeout: 3000 }).catch((error) => `(no snapshot: ${error.message.split('\n')[0]})`);
            appendFileSync(path.join(outDir, 'aria_snapshot.txt'), redact(`\n## t+${seconds}s level ${level}\n${tree}\n`));
          }
        }
        await sleep(ariaIntervalMs);
      }
      await shot('observe_end');
      if (stopError) throw stopError;
      return result();
    }
    // What a person would see now: the accessibility text of every level and the buttons that can be pressed.
    const screenState = async () => {
      let text = '';
      for (const scope of levelScopes) text += await scope.locator('body').ariaSnapshot({ timeout: 2000 }).catch(() => '');
      const buttons = [...text.matchAll(/- button "([^"]+)"(?![^\n]*\[disabled\])/g)].map((m) => m[1]);
      return { text, buttons: [...new Set(buttons)].join(', ') };
    };
    const gameFrames = () => frames.filter((f) => !/^[23]$/.test(f.payload) && !f.payload.includes('"ping"')).length;
    // The Spin click in slices: between them the screen is looked at, so a covered button ends as STALL.
    const clickSpin = async (limitMs, sentBefore) => {
      const button = root.getByRole('button', { name: spinName, exact: true });
      const began = Date.now();
      let seen = '';
      let movedAt = Date.now();
      for (;;) {
        const left = limitMs - (Date.now() - began);
        try {
          await clickInPlace(button, { timeout: Math.max(1, Math.min(left, stallS * 500)) }, step);
          return;
        } catch (error) {
          if (error.name !== 'TimeoutError' || left <= stallS * 500) throw error;
        }
        if (stopError) throw stopError;
        if (spinRequests() > sentBefore) return; // the click did go through
        const screen = await screenState();
        const signature = `${gameFrames()}|${screen.text}`;
        if (signature !== seen) {
          seen = signature;
          movedAt = Date.now();
        } else if (Date.now() - movedAt >= stallS * 1000) {
          throw new CaptureError('STALL', `${spinName} could not be clicked and the screen did not move for ${stallS} s; visible buttons: ${screen.buttons}`, 7);
        }
      }
    };
    // The long wait of a run: it says what it waits for, and stops early when nothing moves (a window nobody presses).
    let manualStarted = 0;
    let manualFailure = ''; // why the last free spin press did not happen
    const watchRound = async (rounds, limitMs, what, byHand = false) => {
      const began = Date.now();
      const tickMs = 1000 * Math.min(heartbeatS, Math.max(1, stallS / 2), byHand ? manualAfterS : Infinity);
      const over = () => stopError || kicked || count('round_finished') >= rounds;
      let seen = '';
      let movedAt = Date.now();
      while (!over()) {
        const left = limitMs - (Date.now() - began);
        if (left <= 0) throw new CaptureError('NO_ROUND_FINISHED', `no round_finished ACK within ${limitMs / 1000} s`, 7);
        await until(over, Math.min(tickMs, left), () => null).catch(() => {});
        if (over()) break;
        const screen = await screenState();
        const signature = `${gameFrames()}|${screen.text}`; // not the presses: a dead window is pressed again and again
        if (signature !== seen) {
          seen = signature;
          movedAt = Date.now();
        }
        const still = Math.round((Date.now() - movedAt) / 1000);
        log(`[+${elapsed()} s] waiting: round_finished ${Math.round((Date.now() - began) / 1000)} s of ${limitMs / 1000} s; screen unchanged ${still} s; buttons: ${screen.buttons}`);
        // A free spin that waits for the player. Pressed only while the bet is answered and its round is open (the
        // loop condition), so the press cannot be a new bet; a new request after it stops the run.
        const sent = spinRequests();
        if (byHand && !over() && still >= manualAfterS && manualStarted < MAX_MANUAL_SPINS && count('spin') >= sent) {
          // Joker Coin has two buttons with this name during free spins: each is tried until one takes the click.
          let why = `no ${spinName} button`;
          for (const spin of await root.getByRole('button', { name: spinName, exact: true }).all()) {
            if (over()) break; // a click that waited may have outlived the round: Spin is a bet again
            why = await clickInPlace(spin, { timeout: 2000 }, step).then(() => '', (error) => error.message.match(
              /[^\n]*(?:intercepts pointer events|not stable|not visible|not enabled|outside of the viewport)[^\n]*/)?.[0].trim()
              ?? error.message.split('\n')[0]);
            if (!why) break;
          }
          if (why && over()) continue; // a click that landed is recorded even when it ended the round
          if (why) {
            manualFailure = `; the free spin press failed: ${redact(why).slice(0, 200)}`;
            log(`[+${elapsed()} s] ${manualFailure.slice(2)}`);
          } else {
            manualStarted += 1;
            pressed.push(`free spin: ${spinName}`);
            step(`free spin started by hand (${manualStarted})`);
            await sleep(Math.max(paceMs, 500));
            if (spinRequests() > sent) throw new CaptureError('SECOND_BET', `${spinName} during the bonus sent a new bet`, 7);
            movedAt = Date.now();
            continue;
          }
        }
        if (still >= stallS) throw new CaptureError('STALL', `the ${what} did not move for ${still} s; visible buttons: ${screen.buttons}${manualFailure}`, 7);
      }
    };
    // The end of a round: a bonus may hold it for minutes and may open its own windows, so the dialogs are pressed again.
    // lost: the answer of the bet never came (a cut took it), so the round may hold a bonus of minutes.
    const waitForRoundEnd = async (rounds, lost = false) => {
      const ack = frames.findLast((f) => isAck(f, 'spin'));
      const bonus = lost || (ack !== undefined && BONUS_STEP.test(ack.payload));
      if (bonus) {
        step(lost ? 'answer lost with the cut: waiting as for a bonus' : 'bonus started');
        bonusRunning = true;
        for (const label of BONUS_WINDOWS) done.delete(label);
        if (!driving) {
          await driver; // the stopped one must be gone before a new one starts
          startDriver();
        }
      }
      try {
        // Never after a cut (asked for or happened): the game may show the base screen, where Spin is a bet.
        const byHand = manualSpins && bonus && !lost && ack !== undefined && dropAfterSpinMs === undefined;
        await watchRound(rounds, bonus ? bonusWaitS * 1000 : actionTimeoutMs, bonus ? 'bonus' : 'round', byHand);
      } finally {
        bonusRunning = false; // after a failure nothing may go on pressing windows
        driving = false;
      }
      await driver;
      if (stopError) throw stopError;
    };

    const cutAndWatch = async (roundsBeforeBet) => {
      await sleep(dropAfterSpinMs);
      const states = count('initial_state');
      const unanswered = count('spin') < spinRequests();
      const requestsBefore = spinRequests();
      roundOpenAtCut = count('round_finished') <= roundsBeforeBet;
      for (const { ws, server } of routes.splice(0)) {
        await server.close().catch(() => {});
        await ws.close({ code: 1012, reason: 'cut by the test' }).catch(() => {});
      }
      log('The connection was cut by the test: waiting for the game to reconnect.');
      await until(() => stopError || kicked || count('initial_state') > states, reconnectWaitS * 1000, () => null).catch(() => {});
      if (stopError) throw stopError;
      if (kicked) return; // another client took the session: the run ends as KICKED, not as a game that did not come back
      reconnected = count('initial_state') > states;
      // Kept with the evidence: "the round was restored" is only true when it was still open at the cut.
      writeFileSync(path.join(outDir, 'reconnect.json'), JSON.stringify({ roundOpenAtCut, reconnected }) + '\n');
      await shot('reconnect');
      if (!reconnected) throw new CaptureError('NOT_RECONNECTED', `the game did not reconnect within ${reconnectWaitS} s after the cut`, 9);
      if (!roundOpenAtCut) log('The round had ended before the cut: the reconnect is recorded, a restored round is not tested by this run.');
      await waitForRoundEnd(roundsBeforeBet + 1, unanswered); // a round that stands still after the reconnect is a failure
      driving = false;
      await shot('after_reconnect');
      if (spinRequests() > requestsBefore) throw new CaptureError('SECOND_BET', 'a spin request left the game after the reconnect: a second bet', 7);
    };

    const showText = async (text) => {
      for (const deadline = Date.now() + actionTimeoutMs; ; await sleep(200)) {
        for (const scope of [...levelScopes].reverse()) {
          const line = scope.getByText(text).filter({ visible: true }).first(); // a hidden copy of the line does not count
          if (await line.count()) {
            return line.scrollIntoViewIfNeeded({ timeout: actionTimeoutMs }).catch((error) => {
              throw new CaptureError('PRESS_FAILED', `could not show "${text}": ${error.message.split('\n')[0]}`, 7);
            });
          }
        }
        if (Date.now() > deadline) throw new CaptureError('PRESS_FAILED', `no text "${text}" on the screen`, 7);
      }
    };

    // --press: named buttons, each clicked exactly once and never retried (a bonus buy is a real bet).
    const usableButtons = async (pattern) => {
      const found = [];
      for (const scope of [...levelScopes].reverse()) {
        const all = scope.getByRole('button', { name: pattern });
        const count_ = await all.count().catch(() => 0);
        for (let i = 0; i < count_; i += 1) {
          const button = all.nth(i);
          if ((await button.isVisible().catch(() => false)) && (await button.isEnabled().catch(() => false))) found.push(button);
        }
      }
      return found;
    };
    const isOnScreen = async (pattern) => {
      for (const scope of levelScopes) {
        for (const button of await scope.getByRole('button', { name: pattern }).all().catch(() => [])) {
          if (await button.isVisible().catch(() => false)) return true; // a disabled one counts, an unseen one does not
        }
      }
      return false;
    };
    const findButton = async (name) => {
      const text = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const started = Date.now();
      const until_ = started + actionTimeoutMs;
      while (Date.now() < until_ && !stopError && !kicked) {
        const exact = await usableButtons(new RegExp(`^${text}$`, 'i'));
        // A purchase never picks one of two: the first could be the bet of the panel behind the store.
        if (exactPress && exact.length > 1) throw new CaptureError('PRESS_AMBIGUOUS', `"${name}" is on ${exact.length} buttons: press by @x,y`, 7);
        if (exact.length > 0) return exact[0];
        // A part of a name is taken only after the exact name had time to appear, and only when one button holds it:
        // a press can be a bet and is never taken back.
        // A button that has the exact name and cannot be pressed yet is waited for, never replaced by another one.
        // exactPress (a purchase): never a part of a name.
        if (!exactPress && Date.now() - started >= Math.min(3000, actionTimeoutMs / 2) && !(await isOnScreen(new RegExp(`^${text}$`, 'i')))) {
          // Whole words and numbers only: "10 USD" is not a part of "110 USD" or of "0.10 USD".
          const partial = await usableButtons(new RegExp(`(?<![\\p{L}\\p{N}.,])${text}(?![\\p{L}\\p{N}])`, 'iu'));
          if (partial.length === 1) return partial[0];
          if (partial.length > 1) throw new CaptureError('PRESS_AMBIGUOUS', `"${name}" fits ${partial.length} buttons: give the full name`, 7);
        }
        await sleep(200);
      }
      if (stopError) throw stopError;
      throw new CaptureError('PRESS_NOT_FOUND', `no button "${name}" on the screen`, 7);
    };
    // The start windows come one after another, with loading between them: the game is playable when Spin can be pressed
    // and no window has appeared for a while.
    const waitForQuietScreen = async () => {
      const settleMs = Math.max(3000, 3 * paceMs);
      const deadline = Date.now() + humanMs;
      let quietSince = Date.now();
      let seen = pressed.length;
      while (Date.now() < deadline && !stopError && !kicked) {
        const playable = await root.getByRole('button', { name: spinName, exact: true }).isEnabled({ timeout: 250 }).catch(() => false);
        if (!playable || pressed.length !== seen || (await openDialogs()).length > 0) {
          seen = pressed.length;
          quietSince = Date.now();
        } else if (Date.now() - quietSince >= settleMs) {
          return;
        }
        await sleep(250);
      }
      if (!stopError && !kicked) log('The screen never went quiet before the deadline: going on, look at the pictures of this run.');
    };
    // REC2: the same game session in a second window of the same browser; the game should send the first one away.
    const openSecondWindow = async () => {
      await withBeat('a quiet screen', waitForQuietScreen());
      if (stopError) throw stopError;
      if (kicked) return; // another client took the session first: that is a failed run, not this test
      const gameUrl = await root.locator('html').evaluate(() => window.location.href); // holds the session: never logged
      step('second window opened');
      const other = await page.context().newPage();
      let connected = false; // the second window has to reach the game server, or the check says nothing
      other.on('websocket', (socket) => {
        if (socket.url().includes(socketFilter)) socket.on('framereceived', () => { connected = true; });
      });
      try {
        const openedAt = Date.now();
        // The error text of a failed load holds the address, and the address holds the session: it is replaced.
        await other.goto(gameUrl).catch(() => { throw new CaptureError('SECOND_WINDOW_FAILED', 'the second window did not load', 7); });
        await until(() => stopError || kicked, secondWindowWaitS * 1000, () => null).catch(() => {});
        if (stopError) throw stopError;
        if (!connected) throw new CaptureError('SECOND_WINDOW_NOT_CONNECTED', 'the second window never reached the game server', 7);
        second = { firstKicked: kicked && kickedAt >= openedAt };
        step(second.firstKicked ? 'the first window was sent away' : `the first window stayed connected for ${secondWindowWaitS} s`);
        await sleep(Math.max(500, paceMs));
        await shot('second_window_first');
      } finally {
        await other.close().catch(() => {});
      }
      if (stopError) throw stopError;
    };
    // The balance the server said last: a double charge shows here even when the screen hides it.
    const lastBalance = () => {
      for (let i = frames.length - 1; i >= 0; i -= 1) {
        const found = frames[i].dir === 'in' && /"balance":"?(-?\d+(?:\.\d+)?)/.exec(frames[i].payload);
        if (found) return Number(found[1]);
      }
      return null;
    };
    const clickTwice = async (sentBefore, roundsBefore) => {
      if (paceMs > 0) await sleep(paceMs);
      if (spinRequests() > sentBefore) throw new CaptureError('SECOND_BET', `an earlier press already sent a bet: "${doubleClick}" is not pressed`, 7);
      // The element itself, not its name: a button that takes its place is never clicked.
      const button = await (await findButton(doubleClick)).elementHandle({ timeout: actionTimeoutMs });
      const before = lastBalance();
      budget();
      await button.click({ timeout: actionTimeoutMs }).catch((error) => {
        throw new CaptureError('PRESS_FAILED', `could not press ${doubleClick}: ${error.message.split('\n')[0]}`, 7);
      });
      const secondClick = await button.click({ timeout: 500 }).then(() => 'done', () => 'button gone');
      pressed.push(`double: ${doubleClick}`);
      step(`double click on ${doubleClick}: second click ${secondClick}`);
      await until(() => stopError || kicked || spinRequests() > sentBefore, actionTimeoutMs, () => null).catch(() => {});
      if (spinRequests() > sentBefore) {
        await withBeat('the answer to the bet', until(() => stopError || kicked || count('spin') > 0, 3 * actionTimeoutMs, () => new CaptureError('NO_SPIN_ACK', 'the bet was never acknowledged', 7)));
        if (stopError) throw stopError;
        await waitForRoundEnd(roundsBefore + 1);
        spinsDone += 1;
      }
      await sleep(Math.max(1000, paceMs)); // a second request a game has queued leaves late
      if (stopError) throw stopError;
      const sent = spinRequests() - sentBefore;
      writeFileSync(path.join(outDir, 'double.json'), JSON.stringify({ button: doubleClick, requests_sent: sent, second_click: secondClick, balance_before: before, balance_after: lastBalance() }) + '\n');
      await shot('double');
      if (sent > 1) throw new CaptureError('DOUBLE_BET', `two clicks on "${doubleClick}" sent ${sent} bets`, 12);
      if (sent === 0) throw new CaptureError('NO_BET', `two clicks on "${doubleClick}" sent no bet`, 13);
    };
    if (press.length > 0 || doubleClick !== null) {
      await withBeat('a quiet screen', waitForQuietScreen());
      if (stopError) throw stopError;
      const sentBefore = spinRequests();
      const roundsBefore = count('round_finished');
      for (const name of press) {
        if (paceMs > 0) await sleep(paceMs);
        if (spinRequests() > sentBefore) throw new CaptureError('SECOND_BET', `an earlier press already sent a bet: "${name}" is not pressed`, 7);
        // A point is for a canvas button: its hidden accessibility element does not react to a click.
        const point = /^@(\d+),(\d+)$/.exec(name);
        // see:<text> presses nothing: it brings that text into view, so the screenshot shows the line a proofreader found.
        const wanted = name.startsWith('see:') ? name.slice(4) : null;
        const button = point || wanted !== null ? null : await findButton(name);
        budget();
        if (wanted !== null) await showText(wanted);
        else if (point) await page.mouse.click(Number(point[1]), Number(point[2]));
        else {
          await clickInPlace(button, { timeout: actionTimeoutMs }, step).catch((error) => {
            throw new CaptureError('PRESS_FAILED', `could not press ${name}: ${error.message.split('\n')[0]}`, 7);
          });
        }
        pressed.push(`press: ${name}`);
        step(`pressed ${name}`);
        await sleep(Math.max(300, paceMs));
        await shot(`press_${name.replace(/\W+/g, '_')}`);
        if (ariaSnapshot) {
          const tree = await root.locator('body').ariaSnapshot({ timeout: 3000 }).catch((error) => `(no snapshot: ${error.message.split('\n')[0]})`);
          appendFileSync(path.join(outDir, 'aria_snapshot.txt'), redact(`\n## after press ${name}\n${tree}\n`));
        }
      }
      if (doubleClick !== null) await clickTwice(sentBefore, roundsBefore);
      // The last press may have bought a round: wait for its answer and its end.
      else await until(() => stopError || kicked || spinRequests() > sentBefore, 10000, () => null).catch(() => {});
      if (doubleClick !== null) {
        // counted and judged above
      } else if (spinRequests() > sentBefore && dropAfterSpinMs !== undefined) {
        await cutAndWatch(roundsBefore);
        spinsDone += 1;
      } else if (spinRequests() > sentBefore) {
        await withBeat('the answer to the bought spin', until(() => stopError || kicked || count('spin') > 0, 3 * actionTimeoutMs, () => new CaptureError('NO_SPIN_ACK', 'the bought spin was never acknowledged', 7)));
        if (stopError) throw stopError;
        await waitForRoundEnd(roundsBefore + 1);
        spinsDone += 1;
      } else if (dropAfterSpinMs !== undefined) {
        throw new CaptureError('NO_SPIN_ACK', 'no spin request followed the presses within 10 s: nothing was bought, so there was nothing to cut', 7);
      } else {
        log('No spin request followed the presses within 10 s: nothing was bought.');
      }
    }
    // What the screen shows once the bets are over (a Gamble button, a result window): frames cannot say that.
    const roundOver = async () => {
      if (!spinsDone) return; // nothing was bet: initial_state.png already is the last picture
      await sleep(paceMs);
      await shot('round_over');
      if (!ariaSnapshot) return;
      const tree = await root.locator('body').ariaSnapshot({ timeout: 3000 }).catch((error) => `(no snapshot: ${error.message.split('\n')[0]})`);
      appendFileSync(path.join(outDir, 'aria_snapshot.txt'), redact(`\n## round over\n${tree}\n`));
    };
    if (spins <= 0) {
      if (secondWindow) await openSecondWindow();
      driving = false;
      await driver; // a dialog click still in flight must not meet the caller's own presses
      await roundOver();
      if (beforeClose) await beforeClose(page);
      if (stopError) throw stopError;
      return result();
    }

    if (ariaSnapshot) {
      snapshotWriter = (async () => {
        const started = Date.now();
        while (driving) {
          await sleep(ariaIntervalMs);
          if (!driving) break;
          const tree = await root.locator('body').ariaSnapshot({ timeout: 3000 }).catch((error) => `(no snapshot: ${error.message.split('\n')[0]})`);
          appendFileSync(path.join(outDir, 'aria_snapshot.txt'), redact(`\n## t+${Math.round((Date.now() - started) / 1000)}s\n${tree}\n`));
        }
      })();
    }
    for (let i = 0; i < spins && !kicked && !stopError; i += 1) {
      let acknowledged = false;
      const acksBefore = count('spin');
      const sentBefore = spinRequests();
      const answered = () => stopError || kicked || count('spin') > acksBefore;
      // A click is repeated only while no spin request has left the game: once it has, another click is a second real bet.
      for (let attempt = 1; attempt <= 3 && !acknowledged && !kicked && !stopError; attempt += 1) {
        await withBeat('a clear screen', waitForClearScreen(i === 0 && attempt === 1 ? spinWaitMs : 5000));
        if (paceMs > 0) await sleep(paceMs);
        if (stopError || kicked) break; // a 429 or a second window came while waiting: no click
        if (spinRequests() > sentBefore) break;
        budget();
        spinAttempts += 1;
        // A stop (429, budget, unknown language) must end the wait at once instead of after the click timeout.
        let stopCheck = () => {};
        const stopped = new Promise((_, reject) => {
          stopCheck = () => {
            if (stopError) reject(stopError);
          };
          waiters.add(stopCheck);
          stopCheck();
        });
        stopped.catch(() => {});
        try {
          await withBeat('the Spin click', Promise.race([clickSpin(i === 0 && attempt === 1 ? spinWaitMs : actionTimeoutMs, sentBefore), stopped]));
          if (dropAfterSpinMs !== undefined) {
            await until(() => stopError || kicked || spinRequests() > sentBefore, actionTimeoutMs, () => new CaptureError('NO_SPIN_ACK', 'the click sent no spin request', 7));
            break; // one bet, then the cut
          }
          await withBeat('the spin answer', until(answered, actionTimeoutMs, () => new CaptureError('NO_SPIN_ACK', `no spin ACK appeared after the click (attempt ${attempt} of 3)`, 7)));
          acknowledged = true;
        } catch (error) {
          if (error === stopError || error.code === 'STALL') throw error;
          if (spinRequests() > sentBefore) break;
          if (attempt === 3) {
            throw error instanceof CaptureError ? error : new CaptureError('NO_SPIN_ACK', `could not press ${spinName}: ${error.message.split('\n')[0]}`, 7);
          }
          // a click that timed out (the button is covered by something) is retried like a click without an ACK
          log(`No spin ACK after attempt ${attempt}: checking the dialogs again and pressing ${spinName} once more.`);
        } finally {
          waiters.delete(stopCheck);
        }
      }
      // With a cut asked for, the answer is not waited for: the cut has to fall while the round is still open.
      if (!acknowledged && !kicked && !stopError && dropAfterSpinMs === undefined && spinRequests() > sentBefore) {
        log(`The spin request was sent: waiting for its ACK without pressing ${spinName} again.`);
        await withBeat('the spin answer', until(answered, 3 * actionTimeoutMs, () => new CaptureError('NO_SPIN_ACK', 'the spin request was sent and never acknowledged (not pressed again: that would be a second bet)', 7)));
      }
      driving = false;
      if (stopError) throw stopError;
      const bets = spinRequests() - sentBefore; // buffered clicks of a dropped socket all go out on reconnect
      if (bets > 1) throw new CaptureError('SECOND_BET', `one spin press sent ${bets} bets`, 7);
      if (kicked) break;
      if (dropAfterSpinMs !== undefined) {
        await cutAndWatch(spinsDone);
        spinsDone += 1;
        break;
      }
      spinsDone += 1;
      await shot(`spin_${spinsDone}`);
      await waitForRoundEnd(spinsDone);
    }
    if (stopError) throw stopError; // a stop set by an earlier step must never end as a quiet exit 0
    if (secondWindow) await openSecondWindow();
    else await roundOver(); // the second window has taken over the session: the first one no longer shows the round
    if (beforeClose) await beforeClose(page);
    if (stopError) throw stopError;
    return result();
  } catch (error) {
    if (error instanceof CaptureError && ['GATE_TIMEOUT', 'NO_INITIAL_STATE', 'NO_SPIN_ACK', 'PRESS_NOT_FOUND', 'PRESS_AMBIGUOUS', 'NOT_RECONNECTED', 'PRESS_FAILED', 'NO_ROUND_FINISHED', 'STALL', 'SECOND_BET', 'DOUBLE_BET', 'NO_BET', 'SECOND_WINDOW_FAILED', 'SECOND_WINDOW_NOT_CONNECTED', 'LANG_NOT_FOUND'].includes(error.code)) await diagnose();
    // The tester's network, not the game: a run must not read as a defect of the slot (live, 2026-12-22).
    const gone = pageErrors.find((line) => line.includes('ERR_INTERNET_DISCONNECTED'));
    if (gone && error instanceof CaptureError && ['GATE_TIMEOUT', 'NO_INITIAL_STATE', 'NO_SPIN_ACK', 'NO_ROUND_FINISHED', 'STALL', 'NOT_RECONNECTED'].includes(error.code)) {
      throw new CaptureError('NETWORK_LOST', `the network was gone during the run (net::ERR_INTERNET_DISCONNECTED), then: ${error.message}`, 10);
    }
    throw error;
  } finally {
    driving = false;
    await Promise.allSettled([driver, snapshotWriter]);
    writeFileSync(path.join(outDir, 'console.txt'), redact(pageErrors.join('\n') || '(none)') + '\n');
    if (keepScreenshots && shotFiles.length > 0) {
      const target = path.join(outDir, 'screenshots');
      mkdirSync(target, { recursive: true });
      for (const file of shotFiles) {
        const copy = path.join(target, path.basename(file));
        cpSync(file, copy);
        keptScreenshots.push(copy);
      }
    }
    rmSync(tempScreenshotsDir, { recursive: true, force: true });
    if (phone) {
      // A dead phone browser may not hold the phone or replace the result of the run.
      // Its tabs are closed first, also those of earlier runs that Chrome brought back without loading them.
      await closeTestTabs(phone, phoneContext, { pageUrl: url, say: log });
      await phoneContext?.close().catch((error) => log(`phone browser not closed: ${error.message.split('\n')[0]}`));
      await phone.close().catch((error) => log(`phone not let go: ${error.message.split('\n')[0]}`));
    } else {
      for (const context_ of browser.contexts()) await context_.close(); // writes the video
      await browser.close();
    }
  }
}

// A missing or unreadable value must stop the run before anything opens: NaN would silently switch the pacing or the budget off.
function numberArg(flag, raw, min) {
  const value = Number(raw);
  if (raw === undefined || raw.trim() === '' || !Number.isFinite(value) || value < min) throw new CaptureError('BAD_ARG', `${flag} needs a number of at least ${min}, got ${raw ?? 'nothing'}`, 2);
  return value;
}

function textArg(flag, raw) {
  if (raw === undefined || raw.startsWith('--')) throw new CaptureError('BAD_ARG', `${flag} needs a value`, 2);
  return raw;
}

function parseArgs(argv) {
  const args = { headed: false, waitForGate: false };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === '--headed') args.headed = true;
    else if (flag === '--wait-for-gate') args.waitForGate = true;
    else if (flag === '--aria-snapshot') args.ariaSnapshot = true;
    else if (flag === '--second-window') args.secondWindow = true;
    else if (flag === '--android') args.android = true;
    else if (flag === '--proxy') args.proxy = textArg(flag, argv[++i]);
    else if (flag === '--keep-screenshots') args.keepScreenshots = true;
    else if (flag === '--exact-press') args.exactPress = true;
    else if (flag === '--manual-spins') args.manualSpins = true;
    else if (flag === '--no-auto-dialogs') args.autoDialogs = false;
    else if (flag === '--out') args.out = textArg(flag, argv[++i]);
    else if (flag === '--lang') args.lang = textArg(flag, argv[++i]);
    else if (flag === '--device') args.device = textArg(flag, argv[++i]);
    else if (flag === '--browser') args.browserName = textArg(flag, argv[++i]);
    else if (flag === '--spins') {
      args.spins = numberArg(flag, argv[++i], 0);
      // 1.5 would pass the loop twice: two bets for a number nobody meant.
      if (!Number.isInteger(args.spins)) throw new CaptureError('BAD_ARG', '--spins needs a whole number', 2);
    }
    else if (flag === '--page-url') args.pageUrl = textArg(flag, argv[++i]);
    else if (flag === '--gate-timeout-s') args.gateTimeoutS = numberArg(flag, argv[++i], 1);
    else if (flag === '--pace-ms') args.paceMs = numberArg(flag, argv[++i], 0);
    else if (flag === '--human-timeout-s') args.humanTimeoutS = numberArg(flag, argv[++i], 0);
    else if (flag === '--observe-s') args.observeS = numberArg(flag, argv[++i], 0);
    else if (flag === '--press') args.press = textArg(flag, argv[++i]).split('|').map((name) => name.trim()).filter(Boolean);
    else if (flag === '--video') args.video = textArg(flag, argv[++i]);
    else if (flag === '--double') args.doubleClick = textArg(flag, argv[++i]);
    else if (flag === '--viewport') args.viewport = textArg(flag, argv[++i]);
    else if (flag === '--bonus-wait-s') args.bonusWaitS = numberArg(flag, argv[++i], 1);
    else if (flag === '--stall-s') args.stallS = numberArg(flag, argv[++i], 1);
    else if (flag === '--heartbeat-s') args.heartbeatS = numberArg(flag, argv[++i], 1);
    else if (flag === '--reconnect-wait-s') args.reconnectWaitS = numberArg(flag, argv[++i], 1);
    else if (flag === '--drop-after-spin') args.dropAfterSpinMs = numberArg(flag, argv[++i], 0);
    else if (flag === '--max-requests') args.maxRequestsPerRun = numberArg(flag, argv[++i], 1);
    else throw new CaptureError('BAD_ARG', `unknown argument ${flag}`, 2);
  }
  // With --press the bought round is the only bet of the run; --double makes its own.
  args.spins ??= args.press || args.doubleClick ? 0 : 1;
  return args;
}

async function main() {
  try {
    const args = parseArgs(process.argv.slice(2));
    const url = args.waitForGate ? args.pageUrl || process.env.ATATA_SLOT_PAGE : args.pageUrl || process.env.ATATA_GAME_URL; // the address on the command line wins
    const options = { url, outDir: args.out, headed: args.headed, waitForGate: args.waitForGate, spins: args.spins };
    for (const key of ['proxy', 'gateTimeoutS', 'paceMs', 'humanTimeoutS', 'observeS', 'autoDialogs', 'lang', 'maxRequestsPerRun', 'device', 'press', 'exactPress', 'doubleClick', 'manualSpins', 'bonusWaitS', 'stallS', 'heartbeatS', 'reconnectWaitS', 'viewport', 'video', 'dropAfterSpinMs', 'browserName', 'secondWindow', 'android']) if (args[key] !== undefined) options[key] = args[key];
    if (args.ariaSnapshot) options.ariaSnapshot = true;
    if (args.keepScreenshots) options.keepScreenshots = true;
    if (!args.out) throw new CaptureError('NO_OUT', 'pass --out <dir>', 2);
    const outcome = await capture(options);
    console.log(JSON.stringify({ framesPath: outcome.framesPath, screenshots: outcome.screenshots.length, kicked: outcome.kicked, pressed: outcome.pressed, spinAttempts: outcome.spinAttempts, requests: outcome.requests, window: outcome.window, video: outcome.video, reconnected: outcome.reconnected, roundOpenAtCut: outcome.roundOpenAtCut, browser: outcome.browser, secondWindow: outcome.secondWindow }));
    // A kicked run is not a finished run: the frames stay, the exit code says why they stop.
    if (outcome.kicked && !outcome.secondWindow?.firstKicked) throw new CaptureError('KICKED', 'force_disconnect during the run: another client opened the demo', 4);
  } catch (error) {
    console.error(error instanceof CaptureError ? error.message : redact(String(error?.stack ?? error)));
    console.log(JSON.stringify({ error: redact(String(error?.message ?? error).split('\n')[0]) })); // the caller reads it: stderr is shown live
    process.exit(error instanceof CaptureError ? error.exitCode : 1);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
