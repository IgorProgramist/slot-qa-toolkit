# ws_capture (S1): passive capture of the game WebSocket

Writes `frames.jsonl` in the contract format (`02_REQUIREMENTS/specs/frame_jsonl_contract.md`), redacted before the write, plus screenshots.

Run from the worklog folder (`code`):

```
node TOOLS/ws_capture/capture.mjs --out <dir> [--headed] [--spins N]            # ATATA_GAME_URL holds a session game URL (env only, never written)
node TOOLS/ws_capture/capture.mjs --out <dir> --headed --wait-for-gate --page-url <public slot page> --spins 3   # the tool presses 18+ and the other start dialogs
```

Live flow in gate mode (nothing by hand, D-022): the tool presses the start dialogs itself, in whatever order the game shows them: cookies -> Reject (privacy-preserving), the 18+ gate (any button with 18 in its name), language -> the chip whose name starts with the code from --lang (default en; es, pt, hy, ka, he, ru and uk are on the window; exit 8 when the code is not there) then Apply, sound -> No, Play. Dialogs are looked for on every level (page, lobby frame, game frame) because a page dialog can cover the game frame where a click would not be refused. Before every Spin click the tool waits until no dialog is open (a person may press one), and the click is retried up to 3 times when no spin ACK follows. `--no-auto-dialogs` leaves the dialogs to a person; `--observe-s N` presses nothing and records frames and the aria tree of every level for N seconds (use it to learn the names of new dialogs, for example on another slot).
Screenshots are written to a temp folder that is deleted at the end; `--keep-screenshots` copies them to `<out>/screenshots` (only for report evidence). With `--aria-snapshot` the tree of the game frame is written to `aria_snapshot.txt` at the start and every 10 s. The window is maximised in `--headed` mode.
A 403 on an image, font, sound or video file (by resource type or file extension) is written to `http_errors.txt` (host and path, no query) and the run goes on; every other 403 and every 429 stops the run (exit 5).

`--device "iPhone 13"` (or `"iPhone 13 landscape"`, any name of the Playwright device list) opens the page at that phone size with touch: Chromium emulation, not the phone's own browser. With `--keep-screenshots` it is the portrait and landscape evidence of REL-10.

Tests (all together before a commit):

```
node --test "TOOLS/ws_capture/tests/*.test.mjs"      # frameline + redact (same vectors as Python)
npx playwright test -c TOOLS/ws_capture              # capture against the local echo Socket.IO server
```

Exit codes: 2 no URL or a bad argument, 3 gate timeout (120 s), 4 kicked (`force_disconnect`, at start or during the run), 5 HTTP 403/429 or request budget, 6 no `initial_state` (also when every dialog was passed), 7 no spin ACK or no `round_finished`, 8 language not on the window, 9 no reconnect after a cut, 10 the network was lost, 12 two clicks sent two bets, 13 two clicks sent no bet.
The Spin click is repeated only while no spin request has left the game: after that the tool only waits (a second click would be a second bet).
Live pacing (D-021): at least 2 s between UI actions (`--pace-ms` default 2000), at most 1000 requests PER RUN (D-031, was 300; --max-requests N; the result returns requests), close every other demo tab first (one live connection per session).

VERIFIED on the live game 2026-12-21 (Milk Runners): the role `button` named Spin and the nested iframe chain `GATE_CHAIN`. The page URL of gate mode comes from `--page-url` or the env var ATATA_SLOT_PAGE. Error codes: NO_ROUND_FINISHED (exit 7) is a missing round_finished ACK.

`requests` in the result counts the HTTP requests of the page plus the tool's own clicks; socket frames are not counted. It is what the 1000 per run limit (D-031) is compared with.

`--press "Buy bonus|STORM SPINS|Buy"` clicks named buttons after `initial_state`, each exactly once (never retried: a bought bonus is a bet). The whole bonus is in that spin ACK. A round with a bonus is waited for up to `--bonus-wait-s` (default 600) for its `round_finished`, and the START window is pressed again if it shows. Exit 7 PRESS_NOT_FOUND when a name is not on the screen.

**A visible window is always full screen**. `--headed` maximises the window through the browser itself; `--viewport` is refused with `--headed` (a fixed page larger than the window pushed the sound buttons off the screen). Points for `--press @x,y` are read from the screenshots, which are saved in page pixels.

`--video <folder>` records the page (1280x800, webm) for bug evidence (D-039). The folder must be outside the evidence folder; videos are not committed and must be watched before they are attached anywhere.

A folder that already holds a capture (an `initial_state` in its frames) is refused: every run takes its own `--out`. The 18+ button is pressed only inside a window (dialog).

A press that cannot be done is `PRESS_FAILED` (exit 7) with `diagnostics.txt`/`.png`. `--drop-after-spin <ms>` cuts the game socket after the first spin or bought bonus (Chromium keeps an open WebSocket through setOffline), waits for the reconnect and the end of the round; the result holds `reconnected`. No second bet is made.

Steps: every run logs `[+N s] step: ...` (window pressed, game open, spin sent, spin answered, bonus started, round finished). While a round is waited for, a `waiting:` line every `--heartbeat-s` (15) names the visible buttons; if nothing moves for `--stall-s` (90) the run ends as `STALL` (exit 7) with diagnostics instead of waiting out the whole bonus time. Bonus windows named `Play` or `START` are pressed every time they open (Milk Runners, 2026-12-22 hang).

`--double <button>` clicks one button twice and counts the bets (`double.json`). `--exact-press` takes `--press` and `--double` names only whole (a purchase). `--manual-spins` presses Spin for each bought free spin that waits for the player.

A press list cannot bet twice (`SECOND_BET`). A failed run prints `{"error": ...}` as its result line; step and waiting lines go to stderr, so a caller must not swallow them.

`--press` takes the exact button name; a part of a name counts only after the exact one had time to appear and only when one button holds it (`PRESS_AMBIGUOUS`). After `--drop-after-spin` a game that does not reconnect within `--reconnect-wait-s` (30) is exit 9 `NOT_RECONNECTED`. `TOOLS/run_live.py` passes `--press`, `--drop-after-spin` and `--video` through. After the cut the round that was bet must still finish (`NO_ROUND_FINISHED` or `STALL`, exit 7); `--drop-after-spin` without `--spins` or `--press` is refused. A part of a name is matched as whole words and numbers. A cut that takes the spin answer is waited for like a bonus (`--bonus-wait-s`); `roundOpenAtCut: false` in the result means the round had ended before the cut, so only the reconnect was tested.

`--browser chromium|firefox|webkit|msedge` picks the browser (default chromium); the result names it with its version. Outside Chromium a headed page gets the screen size (there is no window control).
`--second-window` opens the same game session in a second window after the bets and records whether the first one was sent away (`secondWindow.firstKicked`); that kick is then expected, not exit 4.
