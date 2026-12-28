"""F08 T10: six collections of the public static files, GET only."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api_tests import make_collection  # noqa: E402

NAMES = ["configs", "translations", "assets", "response_time", "security_headers", "game_pages"]


def _evidence(root: Path) -> Path:
    run = root / "slot_milk" / "r1"
    run.mkdir(parents=True)
    (run / "translations.txt").write_text("200 d1.cloudfront.net/c/translations/lang_en.json\n", encoding="utf-8")
    (run / "http_errors.txt").write_text("403 d1.cloudfront.net/assets/a.avif\n", encoding="utf-8")
    return root


def _requests(collection: dict):
    for folder in collection["item"]:
        yield from folder.get("item", [folder])


def test_there_are_six_and_each_is_a_v2_collection_with_requests(tmp_path) -> None:
    built = make_collection.build_all(_evidence(tmp_path))

    assert list(built) == [f"atata_{name}" for name in NAMES]
    for name, collection in built.items():
        assert collection["info"]["schema"].endswith("v2.1.0/collection.json"), name
        assert list(_requests(collection)), name


def test_only_get_of_static_addresses_never_a_bet_or_a_socket(tmp_path) -> None:
    for name, collection in make_collection.build_all(_evidence(tmp_path)).items():
        text = json.dumps(collection)
        assert {item["request"]["method"] for item in _requests(collection)} == {"GET"}, name
        assert not re.search(r"socket\.io|[?&]EIO=|/spin\b|\bwss?://|session=|token=", text), name
        for item in _requests(collection):
            assert "event" in item, (name, item["name"])


def test_what_each_collection_checks(tmp_path) -> None:
    built = make_collection.build_all(_evidence(tmp_path))
    scripts = {name: "\n".join(line for item in _requests(c) for line in item["event"][0]["script"]["exec"])
               for name, c in built.items()}

    assert "assets" in scripts["atata_configs"] and "text\\/html" in scripts["atata_configs"]
    assert "every English key" in scripts["atata_translations"]
    assert "sendRequest" in scripts["atata_assets"] and "setTimeout" in scripts["atata_assets"] and "an image" in scripts["atata_assets"]
    assert "below(5000)" in scripts["atata_response_time"]
    for header in ("Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy", "Content-Security-Policy"):
        assert header in scripts["atata_security_headers"], header
    assert "<title" in scripts["atata_game_pages"]


def test_the_client_address_keeps_the_folder_of_the_slot(tmp_path) -> None:
    configs = make_collection.build_all(_evidence(tmp_path))["atata_configs"]

    assert [item["request"]["url"] for item in _requests(configs)] == ["{{scheme}}://{{host_slot_milk}}/c/index.html"]


def test_they_are_written_one_file_each(tmp_path) -> None:
    files = make_collection.write_all(make_collection.build_all(_evidence(tmp_path)), tmp_path / "out")

    assert [f.name for f in files] == [f"atata_{name}.postman_collection.json" for name in NAMES]
    assert all(json.loads(f.read_text(encoding="utf-8"))["item"] for f in files)
