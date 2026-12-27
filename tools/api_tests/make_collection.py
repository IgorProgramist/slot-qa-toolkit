"""The Postman collection of the public static files of every slot, built from what the recordings asked for.

    py -3.14 -I tools/api_tests/make_collection.py
    newman run testdata/deployment/report/reports/atata_static.postman_collection.json --delay-request 2000 -r cli,junit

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

EVIDENCE = BASE / "testdata/deployment" / "report" / "evidence"
OUT = BASE / "testdata/deployment" / "report" / "reports" / "atata_static.postman_collection.json"  # a sent file
REFUSED = re.compile(r"^403 ([^/\s]+)/(assets/\S+|translations/lang_\w+\.json)$")


DESCRIPTION = """Public static files of the 12 demo slots. GET only: no session, no bet, nothing is changed.

Run (2 s between requests):
    newman run atata_static.postman_collection.json --delay-request 2000 -r cli,junit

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


if __name__ == "__main__":
    built = build()
    print(write(built), sum(len(folder["item"]) for folder in built["item"]), "requests")
