// Local Socket.IO echo server for the capture tests: namespace /slot, acks shaped like the real game (43/slot,<id>[{event,...}]).
// Page query switches: nosocket, kickNow, kickAfterSpin, big, blob=<value in a binary frame>, limited, s=<session value for the handshake>,
// slowAck=<ms> (the spin ACK comes late), quoteKick (a frame that only quotes force_disconnect), tokenAsset (a 403 whose path holds a token).
import http from 'node:http';
import { Server } from 'socket.io';

const PAGE = `<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>
<section role="region" aria-label="Cookie consent" id="cookies" hidden><button id="ck-accept" type="button">Accept</button><button id="ck-reject" type="button">Reject</button></section>
<div role="dialog" aria-label="Age check" id="age" hidden><button id="age-ok" type="button">I am 18+</button></div>
<div role="dialog" aria-label="Launch settings" id="lang" hidden><h2>Choose game language</h2><button id="lang-uk" type="button">uk Ukrainian uk</button><button id="lang-en" type="button">en English</button><button id="lang-es" type="button">es Español</button><button id="lang-he" type="button">he עברית</button><button id="lang-hy" type="button">hy Հայերեն</button><button id="lang-ka" type="button">ka ქართული</button><button id="lang-apply" type="button" disabled>Apply</button></div>
<div role="dialog" aria-label="Play with sound?" id="sound" hidden><button id="snd-no" type="button">No</button><button id="snd-yes" type="button">Yes</button></div>
<div role="dialog" aria-label="Play" id="splash" hidden><button id="play" type="button" disabled>Loading 0%</button></div>
<button id="spin" type="button">Spin</button>
<script src="/socket.io/socket.io.js"></script>
<script>
const q = new URLSearchParams(location.search);
if (q.get('limited')) fetch('/limited');
if (q.get('coverSpin')) { // an invisible full-page layer in front of the Spin button, like a window of the page over the game
  const cover = document.createElement('div');
  cover.style.cssText = 'position:fixed;inset:0;z-index:9999';
  document.body.appendChild(cover);
  setTimeout(() => cover.remove(), Number(q.get('coverSpin')));
}
if (q.get('fetchjson403')) fetch('/assets/config.json');
if (q.get('noTranslation')) fetch('/translations/lang_hy.json'); // live: the language is offered and its file answers 403
if (q.get('fetch403')) fetch('/assets/bonus-intro/mask.avif'); // a game engine loads textures with fetch, not as an <img>
if (q.get('broken')) fetch('/broken/api');
if (q.get('offline')) console.error("WebSocket connection failed: net::ERR_INTERNET_DISCONNECTED");
if (q.get('tokenAsset')) fetch('/assets/token=abc123def456/x.avif');
if (q.get('asset403')) { const img = new Image(); img.src = '/missing.png'; document.body.appendChild(img); }
const spinButton = document.getElementById('spin'), play = document.getElementById('play'), splash = document.getElementById('splash');
function startSplash() { // like the real game: a Play dialog whose button loads first, and a Spin button that is disabled until Play is pressed
  spinButton.disabled = true;
  splash.hidden = false;
  if (q.get('spanish')) splash.setAttribute('aria-label', 'Jugar');
  if (q.get('playWord')) splash.setAttribute('aria-label', q.get('playWord'));
  setTimeout(() => { play.textContent = q.get('playWord') || (q.get('spanish') ? 'Jugar' : 'Play');play.disabled = false; }, Number(q.get('slowPlay')) || 800);
  if (q.get('coverPlay')) { // an invisible layer over the Play button that never goes away
    const cover = document.createElement('div');
    cover.style.cssText = 'position:fixed;inset:0;z-index:9999';
    cover.setAttribute('data-token', 'zz99fake88');
    document.body.appendChild(cover);
  }
  play.onclick = () => { splash.hidden = true;spinButton.disabled = false; if (q.get('limitedOnPlay')) fetch('/limited'); };
}
if (q.get('spanish')) { // the sound window of the Spanish game, as recorded live: no English word, a voice host switch
  const sound = document.getElementById('sound');
  sound.setAttribute('aria-label', '¿Jugar con sonido?');
  sound.insertAdjacentHTML('afterbegin', '<button type="button" role="switch" aria-checked="false">Presentador de voz</button>');
  document.getElementById('snd-yes').textContent = 'Sí';
}
if (q.get('splash')) startSplash();
if (q.get('intro')) { // Glifo: an intro dialog with START, and a button whose name also holds the word "spin"
  const intro = document.createElement('div');
  intro.setAttribute('role', 'dialog');
  intro.setAttribute('aria-label', 'Pay 256 ways');
  intro.style.cssText = 'position:fixed;inset:0;background:#fff';
  intro.innerHTML = '<button type="button">DOUBLE CHANCE spin 0.75</button><button type="button" id="start">START</button>';
  document.body.appendChild(intro);
  intro.querySelector('#start').onclick = () => intro.remove();
}
if (q.get('long')) { // long=1: a rules window whose text is below the fold; the page says when that line is seen
  const rules = document.createElement('div');
  rules.style.cssText = 'height:100px;overflow:auto';
  rules.innerHTML = '<p hidden>vuelan a el calcetin</p><p style="height:2000px">Rules</p><p id="needle">vuelan a el calcetin</p>'; // the first match is a hidden copy
  document.body.appendChild(rules);
  new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) window.liveSocket?.emit('seen', {}, () => {}); }, { root: rules }).observe(rules.querySelector('#needle'));
}
if (q.get('buy')) { // Buy bonus: a store with a tile and a confirm button; the bonus keeps round_finished back for bonusMs
  const store = document.createElement('div');
  store.innerHTML = '<button type="button" id="open" style="position:fixed;right:0;bottom:0;width:100px;height:40px">Buy bonus</button><div role="dialog" aria-label="Store" id="store" hidden>'
    + '<button type="button" id="tile">STORM SPINS 7.50</button><button type="button" id="confirm" hidden>Buy</button></div>';
  document.body.appendChild(store);
  const at = (id) => store.querySelector('#' + id);
  at('open').onclick = () => { at('store').hidden = false; };
  // lateConfirm=<ms>: the confirm button comes late, while 'Buy bonus' is still on the screen.
  at('tile').onclick = () => { setTimeout(() => { at('confirm').hidden = false; }, Number(q.get('lateConfirm')) || 0); };
  if (q.get('ghost')) at('tile').insertAdjacentHTML('beforebegin', '<button type="button" style="width:0;height:0;padding:0;border:0;overflow:hidden">STORM SPINS</button>');
  if (q.get('disabledExact')) at('tile').insertAdjacentHTML('beforebegin', '<button type="button" disabled>STORM SPINS</button>');
  if (q.get('twin')) at('tile').insertAdjacentHTML('afterend', '<button type="button">STORM SPINS DOUBLE 15.00</button>');
  if (q.get('sameName')) at('tile').insertAdjacentHTML('afterend', '<button type="button">STORM SPINS 7.50</button>');
  at('confirm').onclick = () => { at('store').hidden = true; window.buy(); };
}
if (q.get('decoy18')) document.body.insertAdjacentHTML('afterbegin', '<button type="button">Bet 18</button>'); // not the age window
if (q.get('coverBuy')) { // a layer over the game that never goes away: the Buy button is there, a click cannot reach it
  setTimeout(() => { const lid = document.createElement('div'); lid.style.cssText = 'position:fixed;inset:0;z-index:9999'; document.body.appendChild(lid); }, 200);
}
if (q.get('dialogFor')) { // a window over the game that the tool does not press and that closes by itself
  const wait = document.createElement('div');
  wait.setAttribute('role', 'dialog');
  wait.setAttribute('aria-label', 'Notice');
  wait.innerHTML = '<p>Wait</p>';
  document.body.appendChild(wait);
  setTimeout(() => wait.remove(), Number(q.get('dialogFor')));
}
if (q.get('gate')) { // cookies -> 18+ -> language -> sound -> Play, as in the real game
  spinButton.disabled = true;
  const show = (id) => { document.getElementById(id).hidden = false; };
  const hide = (id) => { document.getElementById(id).hidden = true; };
  show('cookies');
  document.getElementById('ck-reject').onclick = () => { hide('cookies'); show('age'); };
  document.getElementById('ck-accept').onclick = () => { window.accepted = true; hide('cookies'); show('age'); };
  let ageClicks = 0; // deafAge=1: the first click is lost, as on a page that is not ready yet (WebKit, live)
  // A long console line whose session value crosses the 300th character, where the diagnostics cut a line.
  if (q.get('pageError')) setTimeout(() => { console.error(JSON.stringify({ note: 'x'.repeat(230), session: 'fakefake77'.repeat(8) })); console.error('asset failed https://cdn.test/a.js?session=abc123');throw new Error('boom from the page'); }, 50);
  document.getElementById('age-ok').onclick = () => { if (q.get('deafAge') === 'always' || (q.get('deafAge') && ageClicks++ === 0)) return;hide('age'); show('lang'); if (window.connectAfterAge) window.connectAfterAge(); if (q.get('lateChips')) lateChips(); if (q.get('moreLang')) moreLang(); };
  // Live: a language outside the favourites is only in the full list, opened by the row that names the current one.
  const moreLang = () => {
    const chip = document.getElementById('lang-uk');
    chip.hidden = true;
    const row = document.createElement('button');
    row.textContent = 'en English en';
    // Live (GLIFO, 2026-12-25): the full list said "Loading game settings…" for seconds before it had any language.
    const loading = document.createElement('p');
    loading.textContent = 'Loading game settings…';
    const slow = Number(q.get('slowList')) || 0;
    const filled = () => { loading.remove(); chip.hidden = false; };
    row.onclick = () => { row.remove(); if (!slow) { filled(); return; } document.getElementById('lang').appendChild(loading); setTimeout(filled, slow); };
    document.getElementById('lang').appendChild(row);
  };
  // Live: the window stood with English chosen and Apply enabled before the other language chips were there.
  const lateChips = () => {
    const others = [...document.querySelectorAll('#lang button:not(#lang-apply):not(#lang-en)')];
    others.forEach((b) => { b.hidden = true; });
    document.getElementById('lang-apply').disabled = false;
    setTimeout(() => others.forEach((b) => { b.hidden = false; }), Number(q.get('lateChips')));
  };
  document.querySelectorAll('#lang button:not(#lang-apply)').forEach((b) => { b.onclick = () => { window.chosenLang = b.textContent.split(' ')[0]; document.getElementById('lang-apply').disabled = false; }; });
  document.getElementById('lang-apply').onclick = () => { hide('lang'); setTimeout(() => show('sound'), Number(q.get('soundGap')) || 0); };
  document.getElementById('snd-no').onclick = () => { hide('sound'); startSplash(); };
}
if (!q.get('nosocket') && !window.quiet) {
  let socket = null;
  const connect = () => { // the real game sends initial_state only AFTER the 18+ gate: with ?gate=1 the socket opens at that click
    socket = io('/slot', { transports: ['websocket'], reconnection: !q.get('noReconnect'), auth: { session: q.get('session') || q.get('s') || 'R' }, query: { kickNow: q.get('kickNow') || '', kickAfterSpin: q.get('kickAfterSpin') || '', kickOnReconnect: q.get('kickOnReconnect') || '', single: q.get('single') || '', slowAck: q.get('slowAck') || '', quoteKick: q.get('quoteKick') || '' } });
    socket.on('connect', () => {
      window.liveSocket = socket;
      const facts = q.get('size') ? { size: window.innerWidth + 'x' + window.innerHeight } : {};
      if (q.get('gl')) { // gl=1: say which renderer draws WebGL, as a canvas game would get it
        const gl = document.createElement('canvas').getContext('webgl2');
        facts.renderer = gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info')?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER);
      }
      socket.emit('initial_state', facts, () => {});
      if (q.get('limitedInPause')) setTimeout(() => fetch('/limited'), Number(q.get('limitedInPause'))); // a 429 while the tool waits
      if (q.get('resend') && window.lastSpin) socket.emit('spin', window.lastSpin, () => {});
      if (window.pending && q.get('restoreMs')) { // restoreMs=<ms>: after a reconnect the game plays the lost round out and finishes it
        const ulid = window.pending;
        window.pending = null;
        setTimeout(() => socket.emit('round_finished', { ulid }, () => {}), Number(q.get('restoreMs')));
      }
      if (q.get('big')) socket.emit('big', {}, () => {});
      // blob=<value>: a binary attachment that carries the value as a session, as a game with binary frames would send it
      if (q.get('blob')) socket.emit('blob', new TextEncoder().encode(JSON.stringify({ session: q.get('blob') })));
    });
  };
  document.getElementById('spin').onclick = () => {
    if (!socket) return;
    if (q.get('swallowFirstSpin') && !window.swallowed) { window.swallowed = true; return; } // like a click that landed on a covering window
    const ulid = 'U' + Date.now();
    window.pending = ulid;
    if (q.get('deadSpin')) return;
    if (q.get('lockSpin')) spinButton.disabled = true;
    if (q.get('swapSpin')) { // the button goes away and another one of the same name stands where it was
      const next = spinButton.cloneNode(true);
      next.onclick = spinButton.onclick;
      spinButton.replaceWith(next);
    }
    window.lastSpin = { bet: 0.5, mode: 'base', ulid };
    socket.emit('spin', window.lastSpin, () => { window.pending = null; socket.emit('round_finished', { ulid }, () => {}); });
    // twoBets=1: one click sends two bets, as buffered clicks do when a dropped socket comes back
    if (q.get('twoBets')) socket.emit('spin', { ...window.lastSpin, ulid: ulid + 'B' }, () => {});
  };
  window.buy = () => {
    const ulid = 'B' + Date.now();
    const finish = () => socket.emit('round_finished', { ulid }, () => {});
    socket.emit('spin', { bet: 0.5, mode: 'bonus', ulid }, () => {
      // introPlay=<n>: like Milk Runners, the bonus opens a window with a Play button, n times in a row (a retrigger).
      // introNext: a window the tool does not know.
      if (q.get('deadPlay')) { // a Play window whose button does nothing
        return setTimeout(() => {
          const dead = document.createElement('div');
          dead.setAttribute('role', 'dialog');
          dead.innerHTML = '<button type="button">Play</button>';
          document.body.appendChild(dead);
        }, 300);
      }
      // manualFs=<n>: like Joker Coin, each free spin waits for a Spin press. manualBet=1: that press sends a new bet.
      if (q.get('manualFs')) {
        let left = Number(q.get('manualFs'));
        spinButton.disabled = false;
        if (q.get('coverFs')) { // a layer over the game while the free spins wait: Spin is seen but cannot be clicked
          const cover = document.createElement('div');
          cover.style.cssText = 'position:fixed;inset:0;z-index:9999';
          document.body.appendChild(cover);
        }
        if (q.get('twoSpins')) { // Joker Coin shows two buttons named Spin during free spins; the first cannot be clicked
          const other = document.createElement('button');
          other.setAttribute('aria-label', spinButton.getAttribute('aria-label') || 'Spin');
          other.textContent = spinButton.textContent;
          other.style.cssText = 'position:fixed;right:0;bottom:0;width:40px;height:40px';
          document.body.insertBefore(other, document.body.firstChild);
          const layer = document.createElement('div');
          layer.style.cssText = 'position:fixed;right:0;bottom:0;width:40px;height:40px;z-index:9999';
          document.body.appendChild(layer);
        }
        if (q.get('lateFinish')) {
          const base = spinButton.onclick;
          setTimeout(() => { finish(); spinButton.onclick = base; }, Number(q.get('lateFinish')));
        }
        if (!q.get('lateFinish')) spinButton.onclick = () => {
          if (q.get('manualBet')) return socket.emit('spin', { bet: 0.5, mode: 'base', ulid: 'X' + Date.now() }, () => {});
          left -= 1;
          if (left === 0) { spinButton.onclick = null; finish(); }
        };
        return;
      }
      const label = q.get('introPlay') ? 'Play' : q.get('introNext') ? 'Next' : null;
      if (label) {
        let left = Number(q.get('introPlay')) || 1;
        const show = () => {
          const intro = document.createElement('div');
          intro.setAttribute('role', 'dialog');
          intro.innerHTML = '<p>10 free spins</p><button type="button">' + label + '</button>';
          document.body.appendChild(intro);
          intro.querySelector('button').onclick = () => { intro.remove(); left -= 1; if (left > 0) setTimeout(show, 600); else finish(); };
        };
        return setTimeout(show, 300);
      }
      if (!q.get('bonusIntro')) return setTimeout(finish, Number(q.get('bonusMs')) || 0);
      const intro = document.createElement('div'); // a window inside the bonus: the round ends only after its button
      intro.setAttribute('role', 'dialog');
      intro.innerHTML = '<button type="button">START</button>';
      document.body.appendChild(intro);
      intro.querySelector('button').onclick = () => { intro.remove(); finish(); };
    });
  };
  if (q.get('gate')) window.connectAfterAge = connect; else connect();
}
</script></body></html>`;

export function startEchoServer(port) {
  const loads = new Map(); // secondLoad=drop|limit|quiet with s=: what the second load of that page gets
  const server = http.createServer((req, res) => {
    const asked = new URL(req.url, 'http://echo').searchParams;
    if (asked.get('secondLoad')) {
      const count = (loads.get(asked.get('s')) ?? 0) + 1;
      loads.set(asked.get('s'), count);
      if (count > 1 && asked.get('secondLoad') === 'drop') return void req.socket.destroy();
      if (count > 1 && asked.get('secondLoad') === 'limit') return void res.writeHead(429).end('slow down');
      if (count > 1) return void res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(PAGE.replace('<script', '<script>window.quiet = true;</script><script'));
    }
    if (req.url.startsWith('/broken/')) return void res.writeHead(500, { 'content-type': 'text/plain' }).end('server error');
    if (req.url.startsWith('/limited')) {
      res.writeHead(429).end('slow down');
      return;
    }
    if (req.url.startsWith('/missing.png') || req.url.startsWith('/assets/') || req.url.startsWith('/translations/')) {
      res.writeHead(403, { 'content-type': 'text/plain' }).end('forbidden'); // like the real CDN answering 403 for an absent asset
      return;
    }
    if (req.url.startsWith('/socket.io/')) return; // handled by Socket.IO
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(PAGE);
  });
  const io = new Server(server);
  const connected = new Set(); // sessions seen: kickOnReconnect kicks the second connection of one
  const holders = new Map(); // single=1: like the real game, one connection per session - a new window takes it over
  io.of('/slot').on('connection', (socket) => {
    const { kickNow, kickAfterSpin, slowAck, quoteKick } = socket.handshake.query;
    const kick = () => {
      socket.emit('force_disconnect', { code: 'force_disconnect', message: 'Game opened in another window' });
      socket.disconnect(true);
    };
    if (kickNow) return kick();
    if (socket.handshake.query.single) {
      const older = holders.get(socket.handshake.auth.session);
      holders.set(socket.handshake.auth.session, socket);
      if (older) {
        older.emit('force_disconnect', { code: 'force_disconnect', message: 'Game opened in another window' });
        older.disconnect(true);
      }
    }
    if (socket.handshake.query.kickOnReconnect) {
      if (connected.has(socket.handshake.auth.session)) return kick();
      connected.add(socket.handshake.auth.session);
    }
    socket.on('initial_state', (_p, ack) => ack({ event: 'initial_state', status: true, code: 'success', data: { player: { balance: 100, nickname: 'User344094' } } }));
    socket.on('ping', (_p, ack) => ack({ event: 'ping', status: true }));
    socket.on('spin', (p, ack) => {
      const answer = () => {
        ack({ event: 'spin', status: true, data: { ulid: p.ulid, bet: p.bet, stake: p.bet, win: 0, player: { balance: 99.5 }, round: { state: p.mode === 'bonus' ? [{ type: 'freeSpinTrigger', totalFs: 8 }] : [] } } });
        if (quoteKick) socket.emit('notice', { text: 'force_disconnect' });
        if (kickAfterSpin) kick(); // same tick as the ACK: the kick always follows the ACK, no timing race with a fast client
      };
      if (Number(slowAck)) setTimeout(answer, Number(slowAck));
      else answer();
    });
    socket.on('round_finished', (_p, ack) => ack({ event: 'round_finished', status: true }));
    socket.on('big', (_p, ack) => ack({ event: 'big', status: true, data: { blob: 'x'.repeat(250000) } }));
  });
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve({ server, io })));
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split(/[\\/]/).pop())) {
  await startEchoServer(Number(process.env.PORT || 5399));
}
