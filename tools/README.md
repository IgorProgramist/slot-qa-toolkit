# ATATA QA, Ігор Колодка

Відкрийте `START_HERE.html` у корені пакета.

- `documents/`: звіти, ручне тестування, відповідь на вакансію, CV, GDD, тест-кейси, чеклісти, супровідне.
- `screenshots/`: `games/<гра>/<розмір вікна>` та `languages/` (знімки кожною мовою і колажі).
- `tools/`: QA-інструменти з тестами; `tools/run_queue` та `tools/media` спільні скрипти; `tools/testdata` записи прогонів гри, на яких ідуть тести. CI/CD у `tools/.github/workflows/` (CI/CD).
- `auto_testing_launch/`: запуск перевірки гри одним кліком (`setup.cmd`, потім `run_<гра>.cmd`).
- `postman/`: колекції перевірок статичних файлів. `agents/`: мої AI-агенти та скіл, з якими працював.

## Запуск (Windows, Python 3.14, Node 21 або новіший, перевірено на 24)

    py -3.14 -m venv .venv
    .venv\Scripts\activate
    pip install -r tools/requirements.txt
    npm install --prefix tools
    npx --prefix tools playwright install chromium firefox webkit msedge
    python -I -m pytest tools -q -p no:cacheprovider

Усі три набори тестів (pytest, node, Playwright) однією командою: `python -I tools/run_tests.py`. Newman не
обов'язковий: без нього його тест пропускається. Службові скрипти здачі (пакування, коміт, звірки документів) сюди не входять.

Числа тестів у документах рахують повний робочий репозиторій: у пакеті тестів менше.

## Живий прогін

Щоб побачити результати, запускати нічого не треба: досить `documents/`. Живий прогін (потрібна мережа):

    python -I tools/run_live.py slot_milk --spins 3

Він відкриває демо на atata.games, робить 3 спіни на віртуальні гроші та пише `report.html` у папку
`tools/testdata/deployment/report/evidence/slot_milk/<дата>_live/`. Без вікна (сервер, Linux) додайте `--viewport 1920x1080`.

Окремих файлів відео в пакеті нема: відео багів на картках Trello. Локальні шляхи в текстах замінені на `<repo>` та `<home>`.

> У пакеті: встановлення за кореневим README.md, спільні скрипти в `tools/run_queue` та `tools/media`. Нотатки стану проєкту та скрипти пакування сюди не входять.

# TOOLS: every script, tool and automation of this worklog lives HERE

Rule: no script, test, Playwright spec or automation lives anywhere else in the worklog (decision D-016). Docs in
04_IMPLEMENTATION describe them; the code is in this folder. Work follows SDD: spec first, tests RED first, then code,
all tests run together. Shared scripts of the repository stay outside this folder.

## Quick start (from the worklog folder)

```
py -3.14 -I tools/run_tests.py                     # pytest, node, Playwright; exit 1 when any fails
py -3.14 -I tools/run_live.py slot_milk --spins 3  # one live run: pause, capture, report.html, secret check
```

## The tools by job

| Job | Folder or script |
|---|---|
| Record the game | `ws_capture/` (capture.mjs, window_matrix.mjs), `run_live.py`, `run_bonuses.py`, `slot_inventory/` |
| Read the record | `frame_decoder/`, `common/frames.py`, `run_slice.py` |
| Money and rounds | `round_checker/`, `config_check/`, `fair_check/`, `spin_stats/` |
| Rules and translations | `rules_check/`, `quote_verify/`, `compare/`, `locale_check/` |
| All 12 slots | `test_cases/` (run_all, case_checks, live_plan, screen_verdicts, matrix_verdicts, bug_slots, page), `testcase_gen/`, `log_triage/` |
| HTTP | `api_tests/` (six Postman collections, see its README) |
| Slow network | `charles/` (throttling presets and a HAR without session values; tried with one spin at 3G and 4G) |
| Reports | `report_build/` (full.py), `gdd_build/` |
| Checks by hand (history, replay, autoplay, turbo, storage) | no tool; notes in `tools/testdata/testing/*_2026-12-23.md` |
| Safety | `common/redact.py`, `common/evidence_scan.py`, `common/pacing.py` |

## Tools added 2026-12-23 (spec 02_REQUIREMENTS/specs/F03_qa_tools.md)

| Need | Command (from the worklog folder) | Gives |
|---|---|---|
| Test a new slot | `py -3.14 -I tools/qa_tools/new_slot.py <slot> <folder>` | one queue file with every live pass; starts nothing |
| Did the game change | `py -3.14 -I tools/qa_tools/watch.py save`, later `compare` | the changed build, config or language file per slot; no network |
| Proofread a language | `py -3.14 -I tools/qa_tools/proofread.py prompt <slot> <lang> <out.txt>`, then `check <slot> <lang> <answers.json>` | only findings whose quote is in the file |
| Trello card texts | `py -3.14 -I tools/qa_tools/cards.py` | `tools/testdata/testing/cards_uk.md` from the report's own records |
| Screen verdicts fast | `py -3.14 -I tools/test_cases/verdict_page.py page <suffix> <check> <bug>`, then `take <csv>` | 12 pictures side by side, the answers land in `screen_verdicts.csv` |
| Bugs by slot | `py -3.14 -I tools/test_cases/dashboard.py` | `reports/QA_DASHBOARD.html` (not sent by default) |
| Free spins that wait for the player | `"manualSpins": true` for the slot in `ws_capture/bonuses.public.json` (run_bonuses adds `--manual-spins`) | Spin is pressed for each free spin; a new bet after a press stops the run |
| One press must be one bet | `py -3.14 -I tools/run_live.py <slot> --double Spin --viewport 1920x1080` (a bonus Buy: `--press "<point>" --double "<price>" --exact-press`) | the bets are counted in `double.json`: one, two or none |
| A slot whose config has no paytable | read it on screen into `config_check/paytables.public.json` | missed wins are then checked for it (Joker 777) |

## Tests: three suites

| Suite | What it covers | Run alone |
|---|---|---|
| pytest | the Python tools; the offline Newman run of the collection | `py -3.14 -B -m pytest TOOLS -q -p no:cacheprovider` |
| node:test | command line, frame line format, redaction | in `ws_capture`: `node --test "tests/*.test.mjs"` |
| Playwright Test | the capture and the window matrix against a local stand-in game | in `ws_capture`: `npx --no-install playwright test -c .` |

A test cannot open the live demo: `live_capture` refuses it under pytest, child processes included (on 2026-12-23 a
test without a fake bought two bonuses with play money). CI never runs against atata.games.

## Live runs

- Play-money demo only. 5 s between runs, in a queue or by hand (D-084), 2 s between actions.
- A 429 or a non-asset 403 stops everything.
- A plan: `test_cases/live_plan.py --root <a new folder> --phase 1|2|3 --write`, then the queue:
  `py -3.14 -X utf8 tools/run_queue/night_queue.py <jobs.jsonl> <ledger.jsonl> --logs <dir> --halt-on "HTTP (429|403) |capture failed \(exit 5\)|DO NOT COMMIT|ERR_INTERNET_DISCONNECTED" --stop-file <dir>/stop`
- Phase 1 is the window matrix, spins, store and rules; phase 2 the purchases; phase 3 Firefox and Edge.
- A canvas button is pressed by a point `@x,y` that holds only on the window size it was read on: the purchase plan
  stores the size and `run_bonuses.py` refuses another one. Look at the picture: a run can end clean with a wrong point.
- Secrets: `common/evidence_scan.py <folder>` before any commit of recordings. It refuses videos it cannot read: keep
  videos outside the folder that gets committed.

## Traps

- Joker Coin bought free spins wait for the player: the capture reports STALL, the game is not frozen.
- WebKit on Windows has no Web Audio, so the games cannot start there.
- Do not edit `ws_capture/capture.mjs` while a queue runs: every job loads it again.
- A new live recording changes counted numbers: rebuild afterwards.

## Setup

Check first: `py -3.14 -m pytest --version`, `node -v` (21 or newer), `newman --version`. Browsers for Playwright:
`npx playwright install chromium firefox webkit msedge`.

Node packages live in a `node_modules` above this folder (`@playwright/test`, `socket.io`), Python packages in
the `py -3.14` environment (pytest, hypothesis, jsonschema, pypdf, Pillow), Newman is installed globally. Ignored by git:
`node_modules/`, `_testbed/`, videos, `playwright-report/`, `test-results/`, run folders of the queues.

## Rules for new code

Python with `py -3.14 -I`, no heredoc-written source, tests in the same tool folder, a run line in the file's docstring,
every new tool named on `reports/QA_pipeline.html` (a test checks it). A tool of this worklog goes here; only a script
shared by the whole repository goes outside it.

## CI

The CI workflow is in `.github/workflows/toolkit.yml`; it runs green in the public repository slot-qa-toolkit.
