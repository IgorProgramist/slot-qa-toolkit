"""One-slot HTML report in Ukrainian: a verdict table and the artefact list with SHA-256.

Every text that comes from a frame passes through `redact()` before it is escaped, so a session value or
the guest uuid cannot reach the report (the guest nickname is shown, D-027). Artefacts are shown by file name only.
"""

import hashlib
from html import escape
from pathlib import Path

from common.redact import redact
from common.verdicts import Finding, Verdict

LABELS = {
    Verdict.MATCH: "збігається",
    Verdict.MISMATCH: "розбіжність",
    Verdict.NOT_STATED: "не вказано в тексті",
    Verdict.NOT_OBSERVED: "не спостерігалось",
}
COLOURS = {
    Verdict.MATCH: "#1b7f3b",
    Verdict.MISMATCH: "#b3261e",
    Verdict.NOT_STATED: "#8a6d00",
    Verdict.NOT_OBSERVED: "#555555",
}
MODE_TEXT = {
    True: "Гра працювала в демо-режимі: ігрові гроші, реальних грошей і акаунтів не було.",
    False: "Увага: гра повідомила, що це не демо-режим.",
    None: "Режим гри: режим не визначено.",
}
LIMITS_TEXT = (
    "Конфігурація, яку надсилає гра, це власні дані гри, а не незалежний аркуш PAR. "
    "Аркуш PAR і GDD математичної команди були недоступні."
)


def _text(value: object) -> str:
    return escape(redact(str(value)))


def _row(finding: Finding) -> str:
    verdict = finding.verdict
    cells = (finding.id, None, finding.expected, finding.actual, finding.source, finding.note)
    parts = []
    for position, cell in enumerate(cells):
        if position == 1:
            parts.append(f'<td class="v-{verdict.value}" data-verdict="{verdict.value}">{LABELS[verdict]}</td>')
        else:
            if isinstance(cell, dict):
                cell = ", ".join(f"{name}={value}" for name, value in cell.items())
            parts.append(f"<td>{_text('немає даних' if cell is None else cell)}</td>")
    return "<tr>" + "".join(parts) + "</tr>"


def _artefact_row(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()  # FileNotFoundError for a missing file, on purpose
    return f"<tr><td>{escape(path.name)}</td><td><code>{digest}</code></td></tr>"


def build_report(
    slot: str,
    findings: list[Finding],
    artefacts: list[Path],
    out: Path,
    fun_mode: bool | None = None,
    rounds: int | None = None,
    partial: str | None = None,
    refused: list[str] | None = None,
) -> Path:
    """Write the report to `out` (a file path) and return it."""
    refused_block = (
        "<h2>Відмовлені запити</h2><p>Спостереження, не вердикт.</p><ul>"
        + "".join(f"<li>{_text(line)}</li>" for line in refused)
        + "</ul>"
        if refused
        else ""
    )
    counts = {verdict: sum(f.verdict is verdict for f in findings) for verdict in Verdict}
    summary = " ".join(
        f'<span class="v-{v.value}">{LABELS[v]}: <b data-count="{v.value}">{counts[v]}</b></span>' for v in Verdict
    )
    checked = counts[Verdict.MATCH] + counts[Verdict.MISMATCH]
    run_lines = "" if rounds is None else f"<p>Перевірено раундів: {rounds}</p>"
    if not checked:
        run_lines += '<p class="v-mismatch">Жодне правило не перевірено: усе «не спостерігалось» чи «не вказано».</p>'
    if partial:
        run_lines += f'<p class="v-mismatch">Прогін неповний: {_text(partial)}</p>'
    css = "".join(f".v-{v.value}{{color:{COLOURS[v]};font-weight:600}}" for v in Verdict)
    table = (
        "<table><tr><th>Перевірка</th><th>Вердикт</th><th>Очікувано</th><th>Фактично</th><th>Джерело</th><th>Примітка</th></tr>"
        + "".join(_row(f) for f in findings)
        + "</table>"
        if findings
        else "<p>Перевірок немає.</p>"
    )
    artefact_rows = "".join(_artefact_row(p) for p in artefacts)
    artefact_block = (
        f"<table><tr><th>Файл</th><th>SHA-256</th></tr>{artefact_rows}</table>" if artefacts else "<p>Артефактів немає.</p>"
    )
    html = f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="utf-8">
<title>Звіт перевірки слота {escape(slot)}</title>
<style>body{{font-family:sans-serif;margin:2rem}}table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left}}{css}</style>
</head>
<body>
<h1>Звіт перевірки слота {escape(slot)}</h1>
<h2>Зведення</h2>
<p>{summary}</p>
{run_lines}
<h2>Режим гри</h2>
<p>{MODE_TEXT[fun_mode]}</p>
<h2>Результати перевірок</h2>
{table}
{refused_block}
<h2>Артефакти і SHA-256</h2>
{artefact_block}
<h2>Обмеження</h2>
<p>{LIMITS_TEXT}</p>
</body>
</html>
"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
