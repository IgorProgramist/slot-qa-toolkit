"""The six Postman collections of the public static files of every slot, built from what the recordings asked for.

    py -3.14 -I tools/api_tests/make_collection.py
    newman run tools/testdata/deployment/report/reports/atata_translations.postman_collection.json --delay-request 2000

Per slot: the eight language files of its host (200, a non-empty JSON object, every English key) and every asset a
recording was refused (200 and an image, so a known missing file stays red until it is served). GET only, no session.
The host of each slot is a collection variable, so the same requests can be run against a stage host.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "tools"))
from locale_check.all_slots import LANGUAGES, prefixes  # noqa: E402

EVIDENCE = BASE / "tools/testdata/deployment" / "report" / "evidence"
OUT_FOLDER = BASE / "tools/testdata/deployment" / "report" / "reports"  # six sent files
OUT = OUT_FOLDER / "atata_translations.postman_collection.json"
REFUSED = re.compile(r"^403 ([^/\s]+)/(assets/\S+|translations/lang_\w+\.json)$")


DESCRIPTION = """Public static files of the 12 demo slots. GET only: no session, no bet, nothing is changed.

Run (2 s between requests):
    newman run atata_translations.postman_collection.json --delay-request 2000 -r cli,junit

Another target (stage or a local stand-in): replace the host of a slot with --env-var "host_<slot>=<host>"; a
plain-HTTP target also needs --env-var "scheme=http".

Checks: the file is served; a language file is a JSON object holding every key of the English file of its slot; a
refused asset is an image. A request whose description names a 403 was already refused in a recording: red is the
expected result until the file is served. A language run on its own has no English keys to compare with: run the folder.

Source: built by make_collection.py from the recordings. Change the generator, never this file."""
SEEN = "A recording was refused this file (403): red until it is served."


def _test(name: str, url: str, checks: list[str], said: str) -> dict:
    exec_lines = ['pm.test("served", function () { pm.response.to.have.status(200); });',
                  'pm.test("in under 5 s", function () { pm.expect(pm.response.responseTime).to.be.below(5000); });', *checks]
    request = {"method": "GET", "url": url, **({"description": said} if said else {})}
    return {"name": name, "request": request,
            "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": exec_lines}}]}


def _language(url: str, code: str, slot: str, said: str) -> dict:
    checks = ['pm.test("sent as JSON", function () { pm.expect(pm.response.headers.get("Content-Type")).to.match(/application\\/json/); });',
              'pm.test("a JSON object with texts", function () { pm.expect(pm.response.json()).to.be.an("object").that.is.not.empty; });']
    if code == "en":
        # The keys of a former run would let the other languages pass against a file nobody asked for now.
        checks.insert(0, f'pm.collectionVariables.unset("en_keys_{slot}");')
        checks.append(f'if (pm.response.code === 200) pm.collectionVariables.set("en_keys_{slot}", JSON.stringify(Object.keys(pm.response.json())));')
        checks.insert(0, f'pm.collectionVariables.unset("en_texts_{slot}");')
        checks.append(f'if (pm.response.code === 200) pm.collectionVariables.set("en_texts_{slot}", pm.response.text());')
    else:
        checks += [
            'pm.test("every English key is there", function () {',
            f'  const english = pm.collectionVariables.get("en_keys_{slot}");',
            '  pm.expect(english, "English keys: run the whole folder").to.be.a("string");',
            '  const texts = pm.response.json();',
            '  pm.expect(texts).to.be.an("object");',
            '  pm.expect(JSON.parse(english).filter((key) => !(key in texts))).to.eql([]);',
            '});',
            # The doubling screen is about money: a word left in English there is BUG-15.
            'pm.test("the doubling screen is translated", function () {',
            f'  const english = JSON.parse(pm.collectionVariables.get("en_texts_{slot}") || "{{}}");',
            '  const texts = pm.response.json();',
            '  const left = Object.keys(english).filter((key) => key.startsWith("GAMBLE_") && /[A-Za-z]{3}/.test(english[key]) && texts[key] === english[key]);',
            '  pm.expect(left).to.eql([]);',
            '});',
        ]
    return _test(f"lang_{code}", url, checks, said)


def _asset(url: str, path: str) -> dict:
    check = ('pm.test("an image", function () { pm.expect(pm.response.headers.get("Content-Type")).to.match(/^image\\//); '
             'pm.expect(pm.response.responseSize).to.be.above(0); });')
    return _test(f"asset {path.removeprefix('assets/')}", url, [check], SEEN)


def _absent(url: str) -> dict:
    """A language nobody offers: the server must say there is no such file, not send another one."""
    check = 'pm.test("not served", function () { pm.expect(pm.response.code).to.be.oneOf([403, 404]); });'
    return {"name": "a language that does not exist", "request": {"method": "GET", "url": url},
            "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": [check]}}]}


def refused(evidence: Path, slot: str) -> dict[str, str]:
    """{path: host} of every asset and language file a recording of the slot was refused."""
    found = {}
    for path in sorted((Path(evidence) / slot).glob("*/http_errors.txt")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if match := REFUSED.match(line.strip()):
                found[match[2]] = match[1]
    return found


def build(evidence: Path = EVIDENCE) -> dict:
    folders, variables = [], [{"key": "scheme", "value": "https"}]
    for slot, prefix in sorted(prefixes(evidence).items()):
        host, _, rest = prefix.partition("/")
        variable = f"host_{slot}"
        variables.append({"key": variable, "value": host})
        missing = refused(evidence, slot)
        base = "{{scheme}}://{{%s}}/" % variable
        items = [_language(f"{base}{rest}lang_{code}.json", code, slot,
                           SEEN if f"{rest}lang_{code}.json" in missing else "") for code in LANGUAGES]
        items += [_asset(base + path if owner == host else f"{{{{scheme}}}}://{owner}/{path}", path)
                  for path, owner in missing.items() if path.startswith("assets/")]
        items.append(_absent(f"{base}{rest}lang_zz.json"))
        folders.append({"name": slot, "description": f"{slot}: language files and refused assets.", "item": items})
    return {"info": {"name": "ATATA demo: public static files of 12 slots", "description": DESCRIPTION,
                     "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
            "variable": variables, "item": folders}


def write(collection: dict, out: Path = OUT) -> Path:
    Path(out).write_text(json.dumps(collection, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return Path(out)


# F08: six collections, one per question. All GET of public static files.
SLOT_PAGES = json.loads((BASE / "tools" / "ws_capture" / "slots.public.json").read_text(encoding="utf-8"))["slots"]
PAGE_URL = {entry["slug"]: entry["url"].replace("https://atata.games", "{{scheme}}://{{site}}") for entry in SLOT_PAGES}


def _get(name: str, url: str, lines: list[str], said: str = "") -> dict:
    request = {"method": "GET", "url": url, **({"description": said} if said else {})}
    return {"name": name, "request": request, "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": lines}}]}


SERVED = 'pm.test("served", function () { pm.response.to.have.status(200); });'
HTML = 'pm.test("a page", function () { pm.expect(pm.response.headers.get("Content-Type")).to.match(/text\\/html/); });'


def _bundle_checks(host: str, folder: str) -> list[str]:
    """The scripts and styles the client page names, each asked for 2 s after the one before."""
    return [SERVED,
            r'const refs = [...pm.response.text().matchAll(/(?:src|href)="((?:\.\/|\/)?assets\/[^"]+\.(?:js|css))"/g)].map((m) => m[1]);',
            'pm.test("names its scripts and styles", function () { pm.expect(refs).to.not.be.empty; });',
            f'const host = pm.variables.replaceIn("{{{{scheme}}}}://{{{{{host}}}}}");',
            f'const folder = pm.variables.replaceIn("{folder}");',
            'refs.forEach(function (ref, at) {',
            '  setTimeout(function () {',
            r'    const address = ref.startsWith("/") ? host + ref : folder + ref.replace(/^\.\//, "");',
            '    pm.sendRequest(address, function (error, answer) {',
            '      pm.test("served: " + ref, function () {',
            '        pm.expect(error).to.be.null;',
            '        pm.expect(answer.code).to.equal(200);',
            '        pm.expect(answer.headers.get("Content-Type")).to.match(/javascript|css/);',
            '      });',
            '    });',
            '  }, 2000 * (at + 1));',
            '});']


def _headers(names: list[str], frame: bool) -> list[str]:
    lines = [f'pm.test("{name} is set", function () {{ pm.response.to.have.header("{name}"); }});' for name in names]
    if frame:
        lines.append('pm.test("cannot be framed by a stranger", function () { pm.expect(Boolean(pm.response.headers.get("X-Frame-Options")) || '
                     '/frame-ancestors/.test(pm.response.headers.get("Content-Security-Policy") || "")).to.be.true; });')
    return lines


def _collection(title: str, about: str, items: list[dict], variables: list[dict]) -> dict:
    said = (f"{about}\n\nGET only: no session, no bet, nothing is changed. Run (2 s between requests):\n"
            "    newman run <this file> --delay-request 2000\nAnother target: --env-var \"host_<slot>=<host>\", --env-var \"site=<host>\"; "
            "a plain-HTTP target also needs --env-var \"scheme=http\".")
    return {"info": {"name": f"ATATA demo: {title}", "description": said,
                     "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
            "variable": variables, "item": items}


def build_all(evidence: Path = EVIDENCE) -> dict[str, dict]:
    """{file stem: collection} of the six."""
    translations = build(evidence)
    hosts = [v for v in translations["variable"] if v["key"] != "scheme"]
    variables = [{"key": "scheme", "value": "https"}, {"key": "site", "value": "atata.games"}, *hosts]
    roots, english = {}, {}
    for slot, prefix in sorted(prefixes(evidence).items()):
        _, _, rest = prefix.partition("/")
        base = "{{scheme}}://{{host_%s}}/" % slot
        roots[slot] = base + rest.removesuffix("translations/") + "index.html"
        english[slot] = f"{base}{rest}lang_en.json"
    pages = {slot: PAGE_URL[slot] for slot in roots if slot in PAGE_URL}
    in_time = 'pm.test("in under 5 s", function () { pm.expect(pm.response.responseTime).to.be.below(5000); });'
    bundle = 'pm.test("names its assets", function () { pm.expect(pm.response.text()).to.match(/assets\\/index-[\\w-]+\\.js/); });'
    refused_items = [item for folder in translations["item"] for item in folder["item"] if item["name"].startswith("asset ")]
    made = {
        "configs": ("game client of each slot", "The client of each slot is served: its index.html and the script it names.",
                    [_get(slot, url, [SERVED, HTML, bundle]) for slot, url in roots.items()]),
        "translations": ("translations of each slot", "The eight language files: served as JSON with every English key, "
                         "the doubling screen translated, and a language that does not exist is not served.",
                         [folder | {"item": [i for i in folder["item"] if not i["name"].startswith("asset ")]} for folder in translations["item"]]),
        "assets": ("assets of each slot", "The scripts and styles each client names are served. Pictures a recording was refused "
                   "are asked again: red until they are served.",
                   [_get(slot, url, _bundle_checks(f"host_{slot}", url.removesuffix("index.html"))) for slot, url in roots.items()] + refused_items),
        "response_time": ("response time", "The game page, the client and the English texts of each slot answer in under 5 s.",
                          [_get(f"{slot} {what}", url, [SERVED, in_time]) for slot in roots
                           for what, url in (("page", pages.get(slot)), ("client", roots[slot]), ("texts", english[slot])) if url]),
        "security_headers": ("security headers", "The headers a browser uses to protect the player, on the game page and on the client.",
                             [_get(f"{slot} page", url, [SERVED, *_headers(["Strict-Transport-Security", "X-Content-Type-Options",
                                                                           "Referrer-Policy", "Content-Security-Policy"], True)])
                              for slot, url in pages.items()]
                             + [_get(f"{slot} client", url, [SERVED, *_headers(["Strict-Transport-Security", "X-Content-Type-Options"], False)])
                                for slot, url in roots.items()]),
        "game_pages": ("game pages", "The page of each slot on the site opens.",
                       [_get(slot, url, [SERVED, HTML, 'pm.test("has a title", function () { pm.expect(pm.response.text()).to.include("<title"); });'])
                        for slot, url in pages.items()]),
    }
    return {f"atata_{name}": _collection(title, about, items, variables) for name, (title, about, items) in made.items()}


def write_all(built: dict[str, dict], folder: Path = OUT_FOLDER) -> list[Path]:
    Path(folder).mkdir(parents=True, exist_ok=True)
    return [write(collection, Path(folder) / f"{stem}.postman_collection.json") for stem, collection in built.items()]


if __name__ == "__main__":
    for made_file in write_all(build_all()):
        print(made_file)
