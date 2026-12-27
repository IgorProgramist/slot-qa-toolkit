"""The collection run for real: Newman against a local stand-in, so each check is seen both passing and failing."""

import json
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api_tests import make_collection  # noqa: E402

NEWMAN = shutil.which("newman")
TEXTS = {"A": "one", "B": "two"}


class Stand(BaseHTTPRequestHandler):
    """es lacks a key, ru is refused, pt is a page and not JSON, one asset is served and one is not."""

    def do_GET(self) -> None:
        name = self.path.rsplit("/", 1)[-1]
        if name in ("lang_ru.json", "lang_zz.json", "gone.avif"):
            return self._send(403, "text/xml", b"<Error/>")
        if name == "back.avif":
            return self._send(200, "image/avif", b"x")
        if name == "lang_uk.json":
            return self._send(200, "application/json", b'["A", "B"]')
        if name == "empty.avif":
            return self._send(200, "image/avif", b"")
        if name == "lang_pt.json":
            return self._send(200, "text/html", b"<html></html>")
        texts = {"A": "uno"} if name == "lang_es.json" else TEXTS
        return self._send(200, "application/json", json.dumps(texts).encode())

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.mark.skipif(NEWMAN is None, reason="newman is not installed")
def test_newman_fails_exactly_what_is_wrong_on_the_target_it_is_pointed_at(tmp_path) -> None:
    run = tmp_path / "evidence" / "slot_a" / "r1"
    run.mkdir(parents=True)
    (run / "translations.txt").write_text("200 d1.cloudfront.net/translations/lang_en.json\n", encoding="utf-8")
    (run / "http_errors.txt").write_text(
        "403 d1.cloudfront.net/assets/back.avif\n403 d1.cloudfront.net/assets/gone.avif\n403 d1.cloudfront.net/assets/empty.avif\n", encoding="utf-8")
    collection = make_collection.write(make_collection.build(tmp_path / "evidence"), tmp_path / "c.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        done = subprocess.run(
            [NEWMAN, "run", str(collection), "--env-var", "scheme=http",
             "--env-var", f"host_slot_a=127.0.0.1:{server.server_port}",
             "-r", "json", "--reporter-json-export", str(tmp_path / "run.json")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    finally:
        server.shutdown()

    report = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))["run"]
    failed = {(failure["source"]["name"], failure["error"]["test"]) for failure in report["failures"]}
    assert done.returncode == 1, done.stdout + done.stderr
    assert report["stats"]["requests"]["total"] == 12
    assert failed == {
        ("lang_es", "every English key is there"),
        ("lang_ru", "served"), ("lang_ru", "a JSON object with texts"), ("lang_ru", "every English key is there"),
        ("lang_ru", "sent as JSON"), ("lang_ru", "the doubling screen is translated"),
        ("lang_pt", "sent as JSON"), ("lang_pt", "the doubling screen is translated"),
        ("lang_pt", "a JSON object with texts"), ("lang_pt", "every English key is there"),
        ("asset gone.avif", "served"), ("asset gone.avif", "an image"),
        ("asset empty.avif", "an image"),
        ("lang_uk", "a JSON object with texts"), ("lang_uk", "every English key is there"),
    }
