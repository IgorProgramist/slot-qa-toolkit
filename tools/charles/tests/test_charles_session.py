import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import charles_session  # noqa: E402

SECRET = "01hzx" + "a" * 21
HAR = {"log": {"entries": [
    {"request": {"url": f"https://game.example/play?session={SECRET}", "headers": [{"name": "Cookie", "value": f"id={SECRET}"}]},
     "response": {"status": 200, "content": {"size": 100}}, "time": 40},
    {"request": {"url": "http://control.charles/recording/start", "headers": []}, "response": {"status": 200, "content": {"size": 1}}, "time": 7},
    {"request": {"url": "https://cdn.example/a.avif", "headers": []}, "response": {"status": 403, "content": {"size": 5}}, "time": 900},
]}}


def fake(tmp_path: Path, asked: list[str], code: int = 0):
    config = tmp_path / "charles.config"
    config.write_text("<configuration><port>443</port></configuration>", encoding="utf-8")

    def get(path: str) -> str:
        asked.append(path)
        return json.dumps(HAR) if path == "session/export-har" else "ok"

    def play(argv: list[str]) -> int:
        asked.append("play " + " ".join(argv))
        return code

    def start(copy: Path):
        asked.append(f"start {copy.name}")
        return lambda: asked.append("stop")

    return {"config": config, "get": get, "play": play, "start": start}


def test_the_game_goes_through_charles_and_the_har_is_kept_without_secrets(tmp_path) -> None:
    asked: list[str] = []
    out = tmp_path / "out"
    assert charles_session.run("https://game.example/play", out, preset="3G", **fake(tmp_path, asked)) == 0
    # Seen live: without a window Charles starts with recording stopped, and an empty session exports nothing.
    assert [a.split()[0] for a in asked] == ["start", "throttling/activate?preset=3G", "recording/start", "session/clear", "play", "session/export-har", "stop"]
    assert "--proxy http://127.0.0.1:8888" in asked[4]
    assert SECRET not in (out / "charles.har").read_text(encoding="utf-8")
    summary = json.loads((out / "charles_summary.json").read_text(encoding="utf-8"))
    assert summary["requests"] == 2 and summary["failed"] == ["403 https://cdn.example/a.avif"] and summary["preset"] == "3G"


def test_a_websocket_that_stayed_open_is_not_a_slow_request() -> None:
    socket = {"request": {"url": "wss://game.example/socket.io/"}, "response": {"status": 101, "content": {"size": 0}}, "time": 83500}
    summary = charles_session.summarize({"log": {"entries": [socket, *HAR["log"]["entries"]]}}, "4G")
    assert [ms for ms, _ in summary["slowest_ms"]] == [900, 40, 7] and summary["requests"] == 4


def test_charles_is_stopped_also_when_the_game_fails_and_the_failure_stays(tmp_path) -> None:
    asked: list[str] = []
    assert charles_session.run("https://game.example/play", tmp_path / "out", **fake(tmp_path, asked, code=3)) == 3
    assert asked[-1] == "stop"


def test_a_request_the_network_cut_counts_as_failed() -> None:
    cut = {"request": {"url": "https://cdn.example/b.avif"}, "response": {"status": 0, "content": {"size": 0}}, "time": 5}

    assert charles_session.summarize({"log": {"entries": [cut]}}, "3G")["failed"] == ["0 https://cdn.example/b.avif"]


def test_a_game_run_that_times_out_still_leaves_the_record(tmp_path) -> None:
    def play(argv: list[str]) -> int:
        raise charles_session.subprocess.TimeoutExpired(argv, 900)

    out = tmp_path / "out"
    code = charles_session.run("https://game.example/play", out, **{**fake(tmp_path, []), "play": play})

    assert code != 0 and (out / "charles.har").is_file() and (out / "charles_summary.json").is_file()


def test_charles_is_ready_only_when_its_menu_is_there() -> None:
    # Seen live: the control page answers before the settings are read, and then says it is disabled.
    pages = iter(["<p>The Web Interface is disabled.</p>", '<a href="throttling/">Throttling</a>'])
    charles_session.wait_ready(lambda path: next(pages), tries=3, sleep=lambda s: None)
    with pytest.raises(RuntimeError, match="Web Interface"):
        charles_session.wait_ready(lambda path: "disabled", tries=2, sleep=lambda s: None)


def test_the_copy_listens_for_https_also_when_443_was_typed_as_433(tmp_path) -> None:
    seen = {}
    parts = fake(tmp_path, [])
    parts["config"].write_text("<sslLocations><port>433</port></sslLocations>", encoding="utf-8")
    start = parts["start"]
    parts["start"] = lambda copy: (seen.update(text=copy.read_text(encoding="utf-8")), start(copy))[1]
    charles_session.run("https://game.example/play", tmp_path / "out", **parts)
    assert "<port>443</port>" in seen["text"] and "433" in parts["config"].read_text(encoding="utf-8")


def test_without_saved_settings_it_says_what_to_do(tmp_path, capsys) -> None:
    parts = fake(tmp_path, [])
    parts["config"] = tmp_path / "nope.config"
    assert charles_session.run("https://game.example/play", tmp_path / "out", **parts) == 2
    assert "Web Interface" in capsys.readouterr().err
