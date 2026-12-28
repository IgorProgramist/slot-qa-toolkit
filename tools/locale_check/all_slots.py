"""Proofreading over every slot: fetch each slot's language files once and check them against its English one.

    py -3.14 -I tools/locale_check/all_slots.py [--evidence <dir>] [--lang-root <dir>] [--out <table.csv>]

The address of a slot's files is read from the translations.txt its capture runs leave. Public static files, one
request every 2 seconds, a file already on disk is not asked for again. The table counts candidates per slot and
language: a person reads each before it becomes a bug.
"""

import argparse
import csv
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date
from collections.abc import Callable
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from locale_check.check import check_locale  # noqa: E402

LANGUAGES = ("en", "es", "pt", "hy", "ka", "he", "ru", "uk")  # the launch window of the demo
PAUSE_S = 2.0
NOTE = re.compile(r"^\d+ (\S+/translations/)lang_[a-z-]+\.json$", re.IGNORECASE)


def prefixes(evidence_root: Path) -> dict[str, str]:
    """slot -> host and folder of its language files, from the newest run that noted one."""
    found: dict[str, str] = {}
    for path in sorted(Path(evidence_root).glob("*/*/translations.txt")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if match := NOTE.match(line.strip()):
                found[path.parent.parent.name] = match.group(1)
    return found


def _get(url: str) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "locale-check/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, b""
    except OSError:  # no such host, a reset, a timeout: noted as 0, the next file is still asked
        return 0, b""


def fetch(prefix: str, codes: list[str], dest: Path, get: Callable[[str], tuple[int, bytes]] | None = None,
          sleep: Callable[[float], None] = time.sleep, refetch: bool = False) -> dict[str, object]:
    """Saves each language that answers with JSON; says what happened to the others."""
    result: dict[str, object] = {}
    for code in codes:
        target = Path(dest) / f"lang_{code}.json"
        if target.exists() and not refetch:
            result[code] = "kept"
            continue
        status, body = (get or _get)(f"https://{prefix}lang_{code}.json")
        sleep(PAUSE_S)
        if status == 200:
            try:
                json.loads(body.decode("utf-8-sig"))
            except ValueError:
                result[code] = "not json"
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
        result[code] = status
        if status == 429:
            break  # a rate limit stops the slot, never a retry
    return result


def summary(lang_root: Path, expected: tuple[str, ...] = ()) -> list[dict[str, object]]:
    """One row per slot and language; an expected language with no file says so instead of vanishing."""
    rows = []
    for english in sorted(Path(lang_root).glob("*/lang_en.json")):
        source = json.loads(english.read_text(encoding="utf-8-sig"))
        for path in sorted(english.parent.glob("lang_*.json")):
            code = path.stem.split("_", 1)[1]
            if code == "en":
                continue
            issues = check_locale(source, json.loads(path.read_text(encoding="utf-8-sig")), code)
            rows.append({"slot": english.parent.name, "language": code, "keys": len(source),
                         "fetched": date.fromtimestamp(path.stat().st_mtime).isoformat(),
                         **Counter(issue.kind for issue in issues)})
        rows += [{"slot": english.parent.name, "language": code, "keys": len(source), "not fetched": 1}
                 for code in expected if code != "en" and not (english.parent / f"lang_{code}.json").exists()]
    return sorted(rows, key=lambda row: (row["slot"], row["language"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--evidence", type=Path, default=TOOLS.parent / "tools/testdata/deployment" / "report" / "evidence")
    parser.add_argument("--lang-root", type=Path, default=TOOLS.parent / "tools/testdata/testing" / "real_samples" / "lang")
    parser.add_argument("--out", type=Path, default=TOOLS.parent / "tools/testdata/testing" / "locale" / "all_slots.csv")
    parser.add_argument("--refetch", action="store_true", help="read again the texts already on disk (after a game update)")
    args = parser.parse_args(argv)
    for slot, prefix in prefixes(args.evidence).items():
        result = fetch(prefix, list(LANGUAGES), args.lang_root / slot, refetch=args.refetch)
        print(f"{slot}: {result}", flush=True)
        if 429 in result.values():
            print("HTTP 429: stopped", file=sys.stderr)
            return 1
    rows = summary(args.lang_root, LANGUAGES)
    if not rows:
        print("nothing swept: the old table stays", file=sys.stderr)
        return 2
    kinds = sorted({key for row in rows for key in row} - {"slot", "language", "keys", "fetched"})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slot", "language", "keys", "fetched", *kinds], restval=0)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} slot-language pairs: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
