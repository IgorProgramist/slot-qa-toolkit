"""PF1: two model extractions of the rules text, each quote verified by code, compared with each other and the config.

    py -3.14 -I tools/rules_check/rules_check.py <lang_en.json> <frames.jsonl> <A.json> <B.json> <slot> <report.html>

Only a fact both extractions found, with the same value, is compared with the config. A number the game client fills
into the text from the config is marked "placement only": the match shows the right sentence uses it, not that it is right.
"""

import argparse
import dataclasses
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.config import parse_initial_state  # noqa: E402
from common.verdicts import Finding, Verdict  # noqa: E402
from compare.compare import compare_facts  # noqa: E402
from config_check.facts import config_facts  # noqa: E402
from config_check.texts import render, rules_text  # noqa: E402
from quote_verify.verify import ExtractedFact, verify_quotes  # noqa: E402
from report_build.minimal import build_report  # noqa: E402
from rules_check.extract import check_schema  # noqa: E402
from slot_inventory.inventory import read_initial_data  # noqa: E402

PLACEMENT = "placement only: the client fills this number into the text from the config"


def load_extraction(path: Path) -> list[ExtractedFact]:
    """Facts of one saved extraction; `UNKNOWN` answers are dropped."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    check_schema(document)
    return [ExtractedFact(f["field"], f["value"], f["quote"]) for f in document["facts"] if f["value"] != "UNKNOWN"]


def run_rules_check(
    source_text: str, extraction_a: Path, extraction_b: Path, config_facts: dict, template: str | None = None
) -> list[Finding]:
    """`source_text` is what the model read; `template` is the same text before the config numbers were filled in."""
    findings: list[Finding] = []
    verified: dict[str, dict[str, ExtractedFact]] = {}
    for name, path in (("A", extraction_a), ("B", extraction_b)):
        facts = load_extraction(path)
        verified[name] = {}
        for fact, result in zip(facts, verify_quotes(source_text, facts), strict=True):
            if result.verdict is Verdict.MATCH:
                verified[name][fact.field] = fact
            else:
                findings.append(Finding(f"quote {name} {fact.field}", result.verdict, result.expected, result.actual, f"extraction {name}", result.note))
    a, b = verified["A"], verified["B"]
    agreed: dict[str, object] = {}
    excluded: set[str] = set()
    for key in sorted(set(a) | set(b)):
        if key in a and key in b and compare_facts({key: a[key].value}, {key: b[key].value})[0].verdict is Verdict.MATCH:
            agreed[key] = a[key].value
            continue
        excluded.add(key)
        if key in a and key in b:
            note = "the extractions disagree: not compared with the config"
            findings.append(Finding(f"extractions {key}", Verdict.MISMATCH, str(a[key].value), str(b[key].value), "extraction A vs B", note))
        else:
            note = f"found by extraction {'A' if key in a else 'B'} only: not compared with the config"
        found = a.get(key) or b[key]
        findings.append(Finding(key, Verdict.NOT_OBSERVED, str(found.value), None, "rules text vs config", note))

    compared = compare_facts(agreed, {key: value for key, value in config_facts.items() if key not in excluded})
    if template is None:
        return findings + compared
    typed = {f.field for f in (*a.values(), *b.values()) if verify_quotes(template, [f])[0].verdict is Verdict.MATCH}
    return findings + [
        dataclasses.replace(f, note=PLACEMENT) if f.id in agreed and f.id not in typed and f.verdict is Verdict.MATCH else f
        for f in compared
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("lang", "frames", "extraction_a", "extraction_b"):
        parser.add_argument(name, type=Path)
    parser.add_argument("slot")
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    data = read_initial_data(args.frames)
    if data is None:
        print("no initial_state in the frames", file=sys.stderr)
        return 2
    if args.extraction_a.resolve() == args.extraction_b.resolve():  # two honest readings may hold the same bytes
        print("A and B are the same extraction: two readings are needed", file=sys.stderr)
        return 2
    config = parse_initial_state(data)
    template = rules_text(json.loads(args.lang.read_text(encoding="utf-8")))
    try:
        findings = run_rules_check(render(template, config), args.extraction_a, args.extraction_b, config_facts(config), template)
    except (OSError, ValueError) as error:  # a missing or malformed extraction: a named error, no half report
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    artefacts = [args.frames, args.lang, args.extraction_a, args.extraction_b]
    print(build_report(args.slot, findings, artefacts, args.out, fun_mode=data.get("game", {}).get("funMode")))
    return 1 if any(f.verdict is Verdict.MISMATCH for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
