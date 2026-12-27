"""The only place a model is called: headless Claude Code (`claude -p`), no API key; the answer is saved with a header.

    py -3.14 -I tools/rules_check/extract.py <lang_en.json> <frames.jsonl> <prompt.md> <out.json> [--model haiku]

The rules text is rendered with the values of that capture's config first (see config_check/texts.py).
"""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jsonschema import Draft202012Validator  # noqa: E402

SCHEMA = json.loads((Path(__file__).with_name("schema.json")).read_text(encoding="utf-8"))
TIMEOUT_S = 600


class ExtractionError(ValueError):
    """The model call failed or its answer is not the agreed JSON."""


def check_schema(document: object) -> None:
    errors = list(Draft202012Validator(SCHEMA).iter_errors(document))
    if errors:
        raise ExtractionError(f"extraction does not fit the schema: {errors[0].message}")


def _answer(stdout: str) -> dict:
    try:
        envelope = json.loads(stdout)
        text = str(envelope["result"])
        if envelope.get("is_error"):
            raise ExtractionError(f"the model call failed: {text[:200]}")
        return json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ExtractionError:
        raise
    except (KeyError, TypeError, ValueError) as error:
        raise ExtractionError(f"no JSON answer from claude: {type(error).__name__}") from error


def extract(prompt_path: Path, text: str, fields: list[str], out: Path, model: str = "haiku") -> Path:
    prompt = Path(prompt_path).read_text(encoding="utf-8")
    message = prompt.replace("{fields}", ", ".join(fields)) + "\n\n<rules_text>\n" + text + "\n</rules_text>\n"
    try:
        done = subprocess.run(
            ["claude.cmd" if sys.platform == "win32" else "claude", "-p", "--output-format", "json", "--model", model, "--tools", ""],
            input=message, capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ExtractionError(f"claude could not run: {type(error).__name__}") from error
    document = _answer(done.stdout)
    check_schema(document)
    header = {
        "model": model,
        "date": date.today().isoformat(),
        "prompt": Path(prompt_path).name,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    Path(out).write_text(json.dumps({"header": header, "facts": document["facts"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return Path(out)


def main(argv: list[str] | None = None) -> int:
    from common.config import parse_initial_state
    from config_check.facts import config_facts
    from config_check.texts import render, rules_text
    from slot_inventory.inventory import read_initial_data

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("lang", "frames", "prompt", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--model", default="haiku")
    args = parser.parse_args(argv)
    data = read_initial_data(args.frames)
    if data is None:
        print("no initial_state in the frames", file=sys.stderr)
        return 2
    config = parse_initial_state(data)
    text = render(rules_text(json.loads(args.lang.read_text(encoding="utf-8"))), config)
    try:
        print(extract(args.prompt, text, sorted(config_facts(config)), args.out, args.model))
    except ExtractionError as error:
        print(f"ExtractionError: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
