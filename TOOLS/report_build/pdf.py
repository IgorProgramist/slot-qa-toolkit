"""The PDF of a report HTML (printed by Chromium) and what is read back from it (T20)."""

import subprocess
from pathlib import Path

from pypdf import PdfReader

PRINTER = Path(__file__).with_name("pdf.mjs")


def build_pdf(report_html: Path, out_pdf: Path) -> Path:
    report_html, out_pdf = Path(report_html).resolve(), Path(out_pdf).resolve()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(
        ["node", str(PRINTER), str(report_html), str(out_pdf)], cwd=PRINTER.parent, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180,
    )
    if done.returncode != 0:
        lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
        cause = next((line for line in lines if "Error" in line), lines[-1] if lines else done.returncode)
        raise RuntimeError(f"pdf not made: {cause}")
    return out_pdf


def pdf_pages(path: Path) -> int:
    return len(PdfReader(path).pages)


def pdf_text(path: Path) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(path).pages)
