---
name: ihor-qa-atata
description: "Runbook for the ATATA QA toolkit (code): how to run the live capture on atata.games demo slots, every flag, the real button names, error codes, safety rules and the traps already hit. Use when running or editing TOOLS/ws_capture, run_live, run_slice, testing a slot live. Also for a new slot, the bug x slot dashboard, the screen verdict page, proofreading language files, watching game changes and Trello card texts (TOOLS/qa_tools)."
---

> **Що це.** Інструкція для Claude Code, з якою я працював над цим тестовим: команди інструментів, правила безпеки демо та пастки, на які вже натрапляли. Англійською, бо її читає модель.
> **Що робить AI:** пише та ганяє інструменти, записує раунди з демо, читає тексти правил. **Що лишається мені:** що вважати багом, які задачі брати та що відправляти.
> **Від помилок моделі:** гроші та виграші перераховує звичайний код, цитата з правил має бути в тексті дослівно, баг записується лише з записаного чи побаченого.
> Шляхи з робочого репозиторію (тут це `code/` та `shared/`), нотатки стану проєкту в пакет не входять.

# ihor-qa-atata: run and extend the ATATA QA toolkit

Worklog: `code\` (call it BASE; every command runs from BASE).

## Commands
```
py -3.14 -I TOOLS/run_live.py <slot> --spins 3          # pause, live capture, report.html, secret check (0 clean, 1 capture failed, 2 bad argument, 3 secret: DO NOT COMMIT, 4 report failed, or a spin was refused and no spin got a round, or an --exact-press run bought nothing, 5 HTTP stop or budget)
py -3.14 -I TOOLS/slot_inventory/inventory.py --day <date>   # without --day: 12 new live runs
py -3.14 -I TOOLS/common/evidence_scan.py <folder>      # before committing new evidence
py -3.14 -I TOOLS/testcase_gen/generate.py <frames> <slot> <out.csv> [lang_en.json]
node TOOLS/ws_capture/capture.mjs --out <dir> --headed --wait-for-gate --page-url https://atata.games/games/<slot>/play --spins 1 --aria-snapshot [--keep-screenshots] [--max-requests N] [--lang en] [--observe-s N]
```
Run long commands in the background and wait for the notification; never poll. Close every other tab of the demo first (one live connection per session: a second client sends `force_disconnect`).
`--device` (never together with `--headed`: the window would not be maximised) takes a Playwright device name ("iPhone 13", "iPhone 13 landscape", "Desktop Chrome"): Chromium emulation, not the phone's own browser. `--spins 0` = only initial_state.
Exit codes of capture.mjs: 2 bad argument, no URL, no out folder or no phone; 3 gate timeout; 4 kicked (another client holds the demo); 5 HTTP stop or budget; 6 no initial_state; 7 any press, spin, stall or round failure (the code name is in the message); 8 language not on the window; 9 no reconnect after a cut; 10 the tester's network dropped, not the game; 12 two clicks sent two bets; 13 two clicks sent no bet. A failed gate or spin writes `diagnostics.txt` and `diagnostics.png`.

## Queue, proofreading, window sizes
- Many live runs: `py -3.14 -X utf8 ../shared/night_queue.py <jobs.jsonl> <ledger.jsonl> --logs <dir> --follow --halt-on "HTTP (429|403) |capture failed \(exit 5\)|DO NOT COMMIT|ERR_INTERNET_DISCONNECTED" --stop-file <file>` (job: id, argv, stall_s, timeout_s, pause_s, once). Run it in the background and a Monitor on its output. `--follow` picks up jobs appended while the queue still runs; a drained queue has exited. Exit 1 also when jobs are left (a stop file or a halt): delete an old stop file first.
- A queued run shows no window: `run_live.py <slot> --viewport 1920x1080 --label rules` (also `--device`); without them a full-screen window opens.
- Translations of every slot: `py -3.14 -I TOOLS/locale_check/all_slots.py` (addresses come from the `translations.txt` each capture leaves) then read `05_TESTING/locale/all_slots.csv`; "fewer sentences" and "no negation" caught BUG-04.
- Window sizes: `node TOOLS/ws_capture/window_matrix.mjs --page-url <slot page> --out <dir>` (one load, 12 sizes, stops before the sound window is answered).
- Every run now writes `console.txt`, `http_errors.txt` (all 4xx/5xx), `translations.txt`; a cut run writes `reconnect.json`; a run with a bet keeps `round_over.png` and an aria "## round over".
- Checks added: RJ-3b (stake = bet x cost of the mode), RJ-10 (data.win = sum of winInfo, silent on Hold&Win).
- Report content: `summary`, `sections` [{title, intro, items}], `checklist` (md table), bug `environment` and `images`, slot `sample_cases`.

## Window and clicks
- A visible window is ALWAYS full screen. The tool maximises it itself; never pass `--viewport` with `--headed` (refused: BAD_ARG). A fixed size pushed the sound buttons off the screen.
- Canvas buttons (Glifo `STORE`) do not react to their hidden accessibility element: `--press "@x,y|7.5 USD"`. Points are CSS pixels of the run's window; screenshots are saved in the same pixels. Runs use `--viewport 1920x1080` (the points of bonuses.public.json); a visible full-screen window here is 1488x874, where those points miss.
- `--press "A|B"` clicks each name once, never retried (a bonus buy is a bet); presses wait until Spin is pressable and no window appears. `--bonus-wait-s N` (600) waits for `round_finished`.
- All three suites: `py -3.14 -I TOOLS/run_tests.py`; never pipe it into grep before a commit (the pipe hides a failed exit code).
- Library questions (Playwright etc.): ask Context7 first.

## Report, bugs, video
- Report: `py -3.14 -I TOOLS/report_build/full.py <reports>/report_content.json <out.html> <out.pdf>` (words in the json, numbers counted from captures; exit 3 = secret, do not send).
- Bug video: `--video <folder outside evidence>`; not committed; watch before attaching.
- `--press` runs make no other bet (spins default 0, refused with --spins).
- Every run takes a new `--out`: a folder that already holds a capture is refused.
- In report_content.json give captures as `evidence/<slot>/*/frames.jsonl` (no run can be left out); a bug with `slot` gets {bonuses} {bonus_bad} {wins} {wins_bad} {overpaid}; `boards: [{capture, seq, step}]` draws a wrong win.
- `run_tests.py` ends with `totals:`. Do not read the PDF in the same turn as the build.
- evidence_scan lists the images it did not read: look at them (a contact sheet with PIL) before the commit.
- Glifo: STORE is a canvas button, `--press "@109,553|7.5 USD"` with `--viewport 1920x1080`.

## Real names on the game
Frame chain: page, `iframe[src*='spingogames.com']`, `iframe[src*='cloudfront.net']` (each slot has its own CloudFront host). Dialogs: cookies `region "Cookie consent"` > `Reject`; the 18+ button (name holds 18); `dialog "Launch settings"` heading "Choose game language" > `en English` + `Apply`; `dialog "Play with sound?"` > `No`; `dialog "Play"` > `Play` after loading. Glifo slots show an intro dialog with `START` (pressed) and a `DOUBLE CHANCE spin ...` button: Spin is matched by the EXACT name. Game buttons: Spin, Gamble, Increase/Decrease bet, Buy bonus, `Bet 0.5 USD`, Turbo, Autoplay, Menu, Sound off, Voice host, Skip.

Missed wins: `py -3.14 -I -X utf8 TOOLS/config_check/missed.py <evidence folder>...` (exit 1 difference, 2 something was not checked).
GDD page of the 12 slots: `py -3.14 -I TOOLS/gdd_build/build.py` (words in gdd_build/content_uk.json, numbers from the recordings).

## Safety rules (D-018, D-022, D-031, D-032)
Play-money demo only; no real accounts, no secrets in any file. Passive capture and normal UI only. 2 s between UI actions, 1000 requests per run, 20 s between queue runs (D-055; pass --pause 20), 120 s by hand; 429 or a non-asset 403 stops; an asset 403 goes to `http_errors.txt`. Browsers: chromium (default), firefox, msedge (`--browser`); WebKit on Windows has no Web Audio, the game cannot start there. Phone profiles run without a window, with GPU flags (software WebGL stalls the canvas).
Redaction (`common/redact.py`, `ws_capture/lib/redact.mjs`, vectors `common/redact_vectors.json`): session*, sessionId, authorization, cookie, api_key, apikey, serverSeed, uuid, keys ending in token, secret or signature, password, jwt, auth, private_key; the same names after `?` or `&` in URLs; binary frames are redacted byte by byte (packed formats are not read). NOT redacted: guest nickname (D-027), serverSeedHash, clientSeed, Socket.IO sid.

## Data facts
- Balance is two-step: spin ACK = before - stake; the win is credited at `round_finished`. A bonus keeps `round_finished` back until its animation ends (longer than 15 s: BON1).
- A bonus is fully inside the spin ACK `round.state`: `freeSpinTrigger`, `freeSpinRetrigger` (totalFs), `updateFreeSpin`, `freeSpinEnd`, `finalWin`.
- Line slots: win = paytable x bet x `meta.lineMultiplier`. Ways slots: `meta.ways`, `meta.multiplier`; recompute from the `reveal` board, do not trust the multiplier (BUG-02 filed, High, on Glifo).
- Rules texts `/translations/lang_en.json` are templates ({cap}, {fs3}); text-vs-config only checks placement.

Main rules of each slot's paytable: `05_TESTING/rules/main_rules.csv` (words in `TOOLS/gdd_build/content_uk.json`, also on the GDD page; `gdd_build/build.py` writes the CSV).

## Live runs
No new live run unless the owner asks: it changes the numbers of the sent files.

UI walks are live runs too: `screens.mjs` makes one demo spin per game, `window_matrix.mjs` and `ui_plan.py` open the live demo.

## Never without the owner (a yes in chat for each action)
Send or upload the zip; write or change a public Trello card; make a repository public; publish a page; delete files or
evidence (list the exact paths in chat first).

## Traps already hit
0. Paytable and rules windows are COLLAPSED blocks ("General rules", "Big wins", "Game info" = RTP, volatility, max win, "Details"). Never write "not shown" before every block is expanded (12-23: RTP was reported missing, it sat in "Game info").
1. A window of the page can cover the game frame; dialogs are looked for on every level.
2. A dialog name is not its label (the language window is "Launch settings").
3. A stop (429, budget) must be thrown, never a quiet exit 0.
4. Judge assets by file extension too (the game fetches textures).
5. Never paste a real value from a live run into a test.
6. A check that reads its expected value from the record under test confirms nothing.
7. After a rule change run ALL suites (Playwright was missed once).
8. `-p no:cacheprovider`, pytest from BASE only, node tests per tool folder.

## Live runs and the hang
- Start live runs with the Monitor tool and filter `step:|waiting:|STALL|NO_|Error|DONE`; never `| tail` (it buffered everything for 10 minutes).
- capture logs every step, a waiting line every `--heartbeat-s`, ends a still screen as STALL (`--stall-s` 90) with diagnostics; `--drop-after-spin <ms>` for reconnect; a press list cannot bet twice.
- STORE points at 1920x1080 live in `TOOLS/ws_capture/bonuses.public.json` (Milk `@956,882`, Glifo `@109,553`): read them there.
- One command for a buy: `py -3.14 -I TOOLS/run_live.py <slot> --viewport 1920x1080 --press "<point of bonuses.public.json>|<price of this slot>" [--drop-after-spin <ms>] [--video <dir>]` (spins 0 by itself). `--press` takes an exact name; a part of a name only when one button holds it (PRESS_AMBIGUOUS). No reconnect after a cut is exit 9 (NOT_RECONNECTED).

## A brand new slot from zero
1. Add its URL to `TOOLS/ws_capture/slots.public.json`.
2. `run_live.py <slot> --spins 0` and read the parse of the config; a gate timeout: `node TOOLS/ws_capture/capture.mjs --out <new dir> --page-url https://atata.games/games/<slot>/play --headed --wait-for-gate --observe-s 300` and press by hand.
3. 30 spins, read mismatches.
4. `locale_check/all_slots.py`.
5. `window_matrix.mjs`.
6. STORE point and prices into `bonuses.public.json`, `run_bonuses.py`; then `qa_tools/new_slot.py` prints the queue of every pass with its stop flags. A config without lines and paytable: read the paytable on screen into `TOOLS/config_check/paytables.public.json` (Joker 777).
7. One `--drop-after-spin` run.
Shrink tools (path from the package root, not from BASE): `shared/` (png_optimize, screen_sheet, video_shrink).
`inventory.py` reuses only the same day's folders: pass `--day` to read old data, without it 12 new live runs start.

## Tools (F03)
```
py -3.14 -I TOOLS/qa_tools/new_slot.py <slot> <folder>      # one queue file with every pass of a slot; prints night_queue with --halt-on and --stop-file
py -3.14 -I TOOLS/test_cases/live_plan.py --root <dir> --phase 1 --write   # queue of all slots; phase 3 is Firefox and Edge
py -3.14 -I TOOLS/run_bonuses.py <slot> --only <name> --viewport 1920x1080
py -3.14 -I TOOLS/run_live.py <slot> --double Spin --viewport 1920x1080     # one button clicked twice: the bets are counted (double.json)
py -3.14 -I TOOLS/run_live.py <slot> --press "<point>" --double "<price>" --exact-press --viewport 1920x1080   # the same for a bonus Buy
py -3.14 -I TOOLS/qa_tools/watch.py save | compare          # build, config, language files against the saved prints
py -3.14 -I TOOLS/qa_tools/proofread.py prompt|check ...    # model reads one language file; a quote must exist
py -3.14 -I TOOLS/qa_tools/cards.py                         # DRAFT card texts in 05_TESTING/cards_uk.md; never paste over a public card, compare (D-072)
py -3.14 -I TOOLS/test_cases/verdict_page.py page <suffix> <check> <bug> | take <csv>
py -3.14 -I TOOLS/test_cases/dashboard.py                   # reports/QA_DASHBOARD.html
py -3.14 -I TOOLS/report_build/short.py <content> <html> <pdf>
```
Traps: Joker Coin bought free spins wait for the player (STALL is not a freeze). Do not edit capture.mjs while a queue
runs. A new live run changes counted numbers: rebuild after it.

Press points hold only on their window size: the purchase plan (bonuses.public.json) is read at 1920x1080.
`--double` exit codes: 0 one bet, 12 DOUBLE_BET, 13 NO_BET; `run_live.py` returns 1 for both, the verdict is `double.json`.
A second spin request after a reconnect is SECOND_BET (7); a purchase with two spin requests fails. Exit 9 = no reconnect after a cut; 7 covers every press,
spin and stall failure (the code name is in the message). Load Monitor with ToolSearch before using it.
Joker Coin free spins wait for a Spin press: its plan has `manualSpins` (run_live.py `--manual-spins`). The game has TWO buttons named Spin then; capture.mjs tries each.
--device with --headed is not refused by the tool: do not combine them. Browsers: chromium by default; firefox, msedge
and webkit are accepted too, but WebKit on Windows starts no slot (no Web Audio).
F03 tools: built; tool 10 (OCR) is built: RapidOCR (`common/ocr.py`), installed with the owner's yes. WebKit on Windows: 0 of 12 slots started (no AudioContext), so it is out of the live plan. The one bug record
is reports/report_content.json: report, short report, card texts and the generated blocks of the pipeline page come from
it; the rest of the pipeline page is typed by hand.

## Before sending and after a card edit
```
py -3.14 -I -X utf8 TOOLS/preflight.py                      # send gate + final zip newer than every sent file
py -3.14 -I -X utf8 TOOLS/qa_tools/card_drift.py            # public board vs approved texts; --approve after reading it
```
`window_matrix.mjs` exits 1 when a button is off screen (BUG-07 does): in a queue that job reads as failed, not as a halt.



## UI checks (screen sizes, every window, languages)
```
py -3.14 -I -X utf8 TOOLS/test_cases/ui_plan.py --out <dir> [--what matrix,screens] [--on phone] [--slot slot_milk] [--lang es|all] [--shapes 16x10,360x703] [--config f.json]   # prints the night_queue command
node TOOLS/ws_capture/window_matrix.mjs --page-url <slot page> --out <dir> --game [--phone] [--shapes 16x10]   # hits.csv, text_issues.csv, no bet
node TOOLS/ws_capture/screens.mjs --page-url <slot page> --out <dir> [--lang es] [--android portrait]   # one demo spin, walk without bets
py -3.14 -I -X utf8 TOOLS/qa_tools/ui_gallery.py --runs <dir> --out <dir>   # gallery.html, findings.csv, drafts.json; baseline ui_baseline.json
py -3.14 -I -X utf8 TOOLS/common/ocr.py <picture|folder> [--find regex]
```
All 12 slots x 8 languages is about 4 h (2 min a walk). Game selectors: .sui-menu__row (buttons only), .sui-rules__summary,
.sui-bonus__info/.sui-bonus__head, .sui-buy or .bonus-buy (slots differ), .sui-field--button, button.sui-icon-btn last = Menu.
Autoplay bets at once: never press it in a walk. A window in full screen cannot be resized: exit full screen first.
Proven on fakes only, not yet on the live demo: `--double`, `--exact-press`, the short wait on a stuck dialog (TODO LIVEPROOF).

## Phone: tabs (2026-12-25, the owner asked twice)
Every Playwright launch on Android force-stops Chrome and opens one more about:blank tab; Chrome brings old tabs back
without loading them, so Playwright does not see them and `context.close()` closes no tab. capture.mjs and
window_matrix.mjs end a phone run with `lib/phone_tabs.mjs` (Chrome's own list; only atata.games and empty tabs).
A new phone tool must call `closeTestTabs(device, context, {pageUrl})` before `context.close()`.
A queue that kills a hung run skips that step: the next phone run closes what it left; after the last phone job of a
queue run the sweep by hand. `phone tabs left open` in a log means the phone is not clean.
Sweep by hand (phone unlocked, Chrome open): `node TOOLS/ws_capture/lib/phone_tabs.mjs`. Keep the screen on while the cable is in: `adb shell svc power stayon usb`;
do not switch it off after runs unless the owner asks.

## Tools (Charles, interruptions, history, checklist)
```
py -3.14 -I -X utf8 TOOLS/charles/charles_session.py --page-url <slot page> --out <dir> [--preset 3G|4G]   # charles.har (secrets cut), charles_summary.json
node TOOLS/ws_capture/interrupt.mjs --page-url <slot page> --out <dir>      # real phone: app switch, double tap, long press; one bet each
py -3.14 -I -X utf8 TOOLS/qa_tools/history_check.py <walk folder>...        # "My bets" against run/frames.jsonl, one-round histories
py -3.14 -I -X utf8 TOOLS/qa_tools/checklist12.py                           # reports/release_checklist_12_uk.md
py -3.14 -I -X utf8 TOOLS/qa_tools/two_readings.py                          # 05_TESTING/bug02_two_readings.md
```
Charles traps: headless starts with recording stopped; "433" typed for 443 is fixed only in the copy; the Windows proxy is not touched; a session/HAR holds tokens until redacted. `capture.mjs --proxy` is for computer browsers, not the phone.

## Cases run in the game (2026-12-25 night)
```
node TOOLS/ws_capture/ui_cases.mjs --page-url <slot> --out <dir> --slot <name> --pictures <abs 05_TESTING/test_cases/pictures> [--spam]
node TOOLS/ws_capture/gamble.mjs   (same flags)                    # Milk: collect, idle 60 s, doubling; judged by server answers
py -3.14 -I -X utf8 TOOLS/test_cases/session_cases.py <dir>        # cut during a spin + second window, all slots
py -3.14 -I -X utf8 TOOLS/test_cases/ui_verdicts.py <dir>          # writes the verdicts into screen_verdicts.csv
node TOOLS/ws_capture/tap_video.mjs --page-url <slot> --out <dir> --bug 20|16
```
Traps: the screen shows a gamble win before the server credits it; a key after round_finished starts a new round (not a double bet); Milk's store button sways (force click) and ignores a click right after its start window; start-button words differ per language and per slot; menu rows are told by icon.

## Cases that need several actions
```
node TOOLS/ws_capture/ui_flows.mjs --page-url <slot page> --out <dir> --slot <slot_name> --pictures <dir>
py -3.14 -I -X utf8 TOOLS/test_cases/ui_verdicts.py <folder of runs>     # merges every ui_cases.json
```
Turbo, resize mid-spin, autoplay (Gamble, store), history and replay, F5 and sound. One F5 only: each load is hundreds of
requests and a run stops at 1000. round_finished carries no balance: a win shows in the next spin. Spin under a start
window reads as enabled: check it is on top. A case from the rules has the key `autoplay|lang_en.json PT_...`.
Cases are written with a title, one action per step and an observed result per step (test_case_form.py holds that).
