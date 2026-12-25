"""T19 / S11: the CI workflow stays read-only and pinned, and nothing that CI runs can reach the live games."""

import re
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
WORKFLOW = TOOLS / ".github" / "workflows" / "toolkit.yml"
NEEDLE = "atata" + ".games"  # joined here so that this file does not hold the address itself
NEEDLES = (NEEDLE, "spingo" + "games.com")  # the site and the host that runs the games
ALLOWED = "guard-allow"  # a line that only names the address (a fake run, a URL check) says so


def ci_files(root: Path) -> list[Path]:
    """Everything a CI run executes: tests, specs, their helpers and the workflow."""
    patterns = ("**/test_*.py", "**/tests/*.mjs", "**/*.spec.mjs", "**/*.test.mjs", ".github/workflows/*.yml")
    found = {path for pattern in patterns for path in root.glob(pattern)}
    return sorted(p for p in found if "test-results" not in p.parts and p.name != Path(__file__).name)


def live_lines(root: Path) -> list[str]:
    return [f"{path.relative_to(root)}:{number}"
            for path in ci_files(root)
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if any(needle in line for needle in NEEDLES) and ALLOWED not in line]


def test_nothing_ci_runs_names_the_live_site_without_saying_why():
    assert len(ci_files(TOOLS)) > 20
    assert live_lines(TOOLS) == []


def test_the_guard_sees_a_planted_address(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "probe.spec.mjs").write_text(f"await page.goto('https://{NEEDLE}/games/x/play');\n", encoding="utf-8")

    assert live_lines(tmp_path) == [f"{Path('tests') / 'probe.spec.mjs'}:1"]


def test_the_workflow_only_reads_is_pinned_and_holds_no_secret():
    text = WORKFLOW.read_text(encoding="utf-8")
    uses = re.findall(r"uses:\s*(\S+)", text)

    assert "permissions:\n  contents: read\n" in text
    assert uses and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step) for step in uses)
    assert "secrets." not in text and "ATATA_GAME_URL" not in text and "${{" not in text
    assert f"0.0.0.0 {NEEDLE}" in text, "the runner must not be able to reach the game at all"
    assert "python TOOLS/run_tests.py" in text


def test_the_run_page_shows_the_totals_and_a_green_main_delivers_the_bundle():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "$GITHUB_STEP_SUMMARY" in text and "shell: bash" in text  # bash keeps a red suite red through the pipe
    delivery = text.split("\n  deliver:\n")[1]
    assert "needs: test" in delivery and "refs/heads/main" in delivery and "upload-artifact@" in delivery
