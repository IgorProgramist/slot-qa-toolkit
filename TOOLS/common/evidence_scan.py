"""Fail-closed secret check of an evidence folder, before it is committed or sent (EVS1).

    py -3.14 -I TOOLS/common/evidence_scan.py <folder>      # 0 clean, 1 hit, 2 nothing to scan / usage

A line is a hit when `redact()` would still change it, or when a long opaque value follows a session key in any
spelling (`redact` knows the JSON and URL forms only). The value is never printed. Images are not read: look at them.
Every other file is read, whatever its suffix.
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.redact import redact  # noqa: E402

# Every other file is read as text; one that cannot be read is a hit, so a video or an archive never passes unseen.
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".avif"}
# The value has to hold a digit, so prose after the word "session" is not flagged; ULID and hex session ids always do.
SESSION_VALUE = re.compile(
    r"session(?:[_-]?id)?(?:%(?:25)*3D|&quot;|&#x27;|[\s=:\\\"'])+(?=[a-z_-]{0,40}[0-9])[a-z0-9_-]{16,}", re.IGNORECASE
)

# Header shapes: {"name":"session","value":...} and "Cookie: ...", "Authorization: Bearer ..." lines.
HEADER_VALUE = re.compile(
    r'"name"\s*:\s*"(?:[a-z0-9_-]*(?:session|token|secret|api[_-]?key)|authorization|(?:set-)?cookie|sid)"\s*,\s*"value"\s*:\s*"(?!R")[^"]{6,}"'
    r'|\b(?:set-cookie|cookie|authorization|x-api-key|x-auth-token)\s*:\s*(?!R\b)(?:bearer\s+|basic\s+)?[^\s"\']{8,}',
    re.IGNORECASE,
)


# A token with no key name (JWT), a session inside a URL path, and value keys the game does not use today.
OTHER_SECRET = re.compile(
    r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}"
    r"|/session/(?=[a-z_-]{0,40}[0-9])[a-z0-9_-]{16,}"
    r'|\\?"(?:jwt|password|passwd|private_?key|auth)\\?"\s*:\s*\\?"(?!R\\?")[^"\\]{6,}',
    re.IGNORECASE,
)

# The same value keys holding a number: `redact` rewrites strings only, so such a value reaches the file as it is.
NUMBER_SECRET = re.compile(
    r'\\?"(?:[a-z0-9_-]*(?:session(?:[_-]?id)?|token|secret|api[_-]?key)|password|passwd|private_?key|auth)\\?"\s*:\s*\d{8,}',
    re.IGNORECASE,
)


class EmptyEvidenceError(ValueError):
    """There is no text file to scan: a check that looked at nothing cannot say "clean"."""


@dataclass(frozen=True)
class Hit:
    file: str
    line: int
    kind: str  # "unredacted", "session-value" or "unreadable"


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader  # only needed for the report folder

    return "\n".join(page.extract_text() for page in PdfReader(path).pages)


def scan_file(path: Path, name: str | None = None) -> list[Hit]:
    """Hits of one file (text or PDF)."""
    path, name = Path(path), name or Path(path).name
    try:
        text = _pdf_text(path) if path.suffix.lower() == ".pdf" else path.read_text(encoding="utf-8")
    except Exception:  # not UTF-8, or a PDF that cannot be parsed: never a pass
        return [Hit(name, 0, "unreadable")]
    hits: list[Hit] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if redact(line) != line:
            hits.append(Hit(name, number, "unredacted"))
        elif SESSION_VALUE.search(line) or HEADER_VALUE.search(line) or OTHER_SECRET.search(line) or NUMBER_SECRET.search(line):
            hits.append(Hit(name, number, "session-value"))
    if not hits and redact(text) != text:  # a key and its value on separate lines
        hits.append(Hit(name, 0, "unredacted"))
    return hits


def scan_folder(folder: Path) -> list[Hit]:
    folder = Path(folder)
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() not in IMAGE_SUFFIXES)
    if not files:
        raise EmptyEvidenceError(f"no file to scan in {folder.name}")
    hits: list[Hit] = []
    for path in files:
        hits += scan_file(path, path.relative_to(folder).as_posix())
    return hits


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: evidence_scan.py <folder>", file=sys.stderr)
        return 2
    try:
        hits = scan_folder(Path(argv[0]))
    except EmptyEvidenceError as error:
        print(f"EmptyEvidenceError: {error}", file=sys.stderr)
        return 2
    folder = Path(argv[0])
    images = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES)
    if images:
        print(f"images not read, look at them ({len(images)}): {', '.join(images)}")
    for hit in hits:
        print(f"{hit.file}:{hit.line} {hit.kind}")
    print(f"hits={len(hits)}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
