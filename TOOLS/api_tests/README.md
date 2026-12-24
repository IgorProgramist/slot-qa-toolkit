# api_tests: the Postman collection of the public static files

What it proves: for each of the 12 demo slots the eight language files and every asset a recording was refused are
asked over plain HTTP, without a browser. GET only: no session, no bet, nothing changes on the server.

## Quick start (from the worklog folder)

```
py -3.14 -I TOOLS/api_tests/make_collection.py
newman run 06_DEPLOYMENT/TECHNICAL_ASSIMENT/reports/atata_static.postman_collection.json --delay-request 2000 -r cli,junit --reporter-junit-export 05_TESTING/api_tests_<day>/newman.xml
```

The collection is a sent file (seventh in `06_DEPLOYMENT/SEND.md`). It is generated: change `make_collection.py`, never
the JSON. In Postman: Import, choose the file, run the collection. Running it inside the Postman app has not been tried.

## Variables

| Variable | Default | Override |
|---|---|---|
| `scheme` | `https` | `--env-var "scheme=http"` for a plain-HTTP stand-in |
| `host_<slot>` | the CloudFront host the recordings used | `--env-var "host_slot_milk=stage.example"` |
| `en_keys_<slot>` | set by the run itself | none: it is how one request passes the English keys to the next |

An `--env-var` value wins over the collection variable (Newman puts it in the environment scope). There is no secret in
any of them.

## Checks

| Request | Passes when |
|---|---|
| `lang_<code>` | 200, a non-empty JSON object, every key of the slot's `lang_en.json` (presence, not the wording) |
| `asset <path>` | 200, `Content-Type: image/*`, a non-empty body |

An asset some recording was refused may be served now: it then passes although its description still names the 403.

Run a whole slot folder (`--folder slot_milk`): a single language request has no English keys to compare with.

## Reading a red result (run of 2026-12-23: 130 requests, 344 checks, 71 red checks in 40 requests)

| Red | Requests | Meaning |
|---|---|---|
| refused asset | 25 | the server answers 403; the request's description says a recording saw it. Known. |
| Milk `lang_hy`, `lang_ka`, `lang_he` | 3 | 403. `hy` is BUG-05. |
| "every English key is there" | 12 | Santa's Jugs and Sekhmet's Jugs lack 18 keys, Joker Coin 2. They are labels, names and number ranges: seen on screen (Santa's Jugs, es): the game shows the English text, no empty place. Not filed as a bug. |

The counts are those of that run (`05_TESTING/api_tests_2026-12-23/newman.log`, the console output saved to a file).
Anything else red is new: find the request in the output and compare with that run.

## Tests of the collection itself

`tests/test_make_collection.py` reads the generator. `tests/test_collection_run.py` runs Newman against a local server
that is wrong on purpose and expects exactly those checks to fail. It is skipped when Newman is not installed.

```
py -3.14 -B -m pytest TOOLS/api_tests -q -p no:cacheprovider
```

## Not used, and why

- Postman Flows: needs a signed-in Postman account or the desktop app; the chain here is one variable.
- Postman CLI and the v3 (YAML) collection format: not installed; Newman runs the v2.1 file.
- Saved example responses and a mock server: the local stand-in in the tests covers the failure cases.
