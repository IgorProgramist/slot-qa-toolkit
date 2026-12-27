"""T19 / S11: the CI workflow stays read-only and pinned, and nothing that CI runs can reach the live games."""

import json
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
    assert "python tools/run_tests.py" in text


def test_the_run_page_shows_the_totals_and_a_green_main_delivers_the_bundle():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "$GITHUB_STEP_SUMMARY" in text and "shell: bash" in text  # bash keeps a red suite red through the pipe
    delivery = text.split("\n  deliver:\n")[1]
    assert "needs: test" in delivery and "refs/heads/main" in delivery and "upload-artifact@" in delivery


LIVE = TOOLS / ".github" / "workflows" / "live-demo.yml"


def test_the_live_workflow_runs_only_by_hand_one_at_a_time_on_a_listed_game() -> None:
    text = LIVE.read_text(encoding="utf-8")
    slots = [slot["slug"] for slot in json.loads((TOOLS / "ws_capture" / "slots.public.json").read_text(encoding="utf-8"))["slots"]]
    triggers = text.split("\non:\n")[1].split("\nconcurrency:")[0]

    assert triggers.lstrip().startswith("workflow_dispatch:")
    assert not re.search(r"^  (push|pull_request|schedule):", triggers, re.M) and "retry" not in text
    assert re.findall(r"^          - (\S+)$", triggers, re.M) == [*slots, "all"]
    assert "group: live-demo" in text and "cancel-in-progress: false" in text
    assert "permissions:\n  contents: read\n" in text and "secrets." not in text
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step) for step in re.findall(r"uses:\s*(\S+)", text))
    assert 'run_game.py "$GAME"' in text  # the input reaches the shell as data, never pasted into the command


def test_the_live_workflow_has_time_for_every_game_in_one_run() -> None:
    # live-demo #3: one game took five and a half minutes on the runner; a job cut by its limit uploads nothing
    text = LIVE.read_text(encoding="utf-8")
    games = len(re.findall(r"^          - slot_\S+$", text, re.M))

    assert int(re.search(r"^    timeout-minutes: (\d+)", text, re.M).group(1)) >= games * 10


def test_the_live_workflow_never_uploads_a_folder_that_holds_a_secret() -> None:
    text = LIVE.read_text(encoding="utf-8")
    assert "id: play" in text and 'echo "code=$code" >> "$GITHUB_OUTPUT"' in text
    assert "if: always() && steps.play.outputs.code != '' && steps.play.outputs.code != '3'" in text


def test_every_script_a_workflow_runs_exists_with_the_same_letter_case() -> None:
    # live-demo #2: "tools/launch/run_game.py" in the repository whose folder is "tools": Linux found nothing
    import os

    for workflow in (LIVE, LIVE.with_name("toolkit.yml")):
        for path in re.findall(r"python[0-9.]*(?: -[A-Za-z]+(?: utf8)?)* ([\w./-]+\.py)", workflow.read_text(encoding="utf-8")):
            here = LIVE.parents[3]
            for part in path.split("/"):
                assert part in os.listdir(here), f"{workflow.name}: {path}"
                here = here / part
