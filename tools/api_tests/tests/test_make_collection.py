"""F02 Task 10: a Postman collection of the public static files of every slot, built from the recordings."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from api_tests import make_collection  # noqa: E402

LANGUAGES = ("en", "es", "pt", "hy", "ka", "he", "ru", "uk")


def _evidence(root: Path) -> Path:
    run = root / "slot_a" / "r1"
    run.mkdir(parents=True)
    (run / "translations.txt").write_text("200 d1.cloudfront.net/translations/lang_en.json\n", encoding="utf-8")
    (run / "http_errors.txt").write_text(
        "403 d1.cloudfront.net/assets/bonus-intro/a.avif\n403 d1.cloudfront.net/assets/bonus-intro/a.avif\n"
        "403 d1.cloudfront.net/translations/lang_hy.json\n403 d1.cloudfront.net/undefined\n", encoding="utf-8")
    return root


def _resolved(collection: dict, url: str) -> str:
    for variable in collection["variable"]:
        url = url.replace("{{" + variable["key"] + "}}", variable["value"])
    return url


def _scripts(folder: dict) -> dict[str, str]:
    return {item["name"]: "\n".join(item["event"][0]["script"]["exec"]) for item in folder["item"]}


def test_each_slot_asks_for_its_eight_language_files_and_each_refused_asset_once(tmp_path) -> None:
    collection = make_collection.build(_evidence(tmp_path))

    [folder] = collection["item"]
    urls = [_resolved(collection, item["request"]["url"]) for item in folder["item"]]
    assert folder["name"] == "slot_a" and collection["info"]["schema"].endswith("v2.1.0/collection.json")
    assert [u for u in urls if "lang_" in u and "lang_zz" not in u] == [f"https://d1.cloudfront.net/translations/lang_{c}.json" for c in LANGUAGES]
    assert urls.count("https://d1.cloudfront.net/assets/bonus-intro/a.avif") == 1
    assert not [u for u in urls if "undefined" in u] and len(urls) == 10


def test_every_request_asserts_what_it_expects(tmp_path) -> None:
    [folder] = make_collection.build(_evidence(tmp_path))["item"]

    scripts = {item["name"]: "\n".join(item["event"][0]["script"]["exec"]) for item in folder["item"]}
    assert all("pm.response.to.have.status(200)" in script for name, script in scripts.items() if name != "a language that does not exist")
    assert "pm.response.json()" in scripts["lang_en"] and "content-type" not in scripts["lang_en"]
    assert "Content-Type" in scripts["asset bonus-intro/a.avif"]


def test_the_collection_is_written_as_json(tmp_path) -> None:
    out = make_collection.write(make_collection.build(_evidence(tmp_path)), tmp_path / "c.json")
    assert json.loads(out.read_text(encoding="utf-8"))["info"]["name"]


def test_the_host_of_a_slot_is_a_collection_variable_another_target_can_replace(tmp_path) -> None:
    collection = make_collection.build(_evidence(tmp_path))

    assert collection["variable"] == [{"key": "scheme", "value": "https"}, {"key": "host_slot_a", "value": "d1.cloudfront.net"}]
    [folder] = collection["item"]
    assert all(item["request"]["url"].startswith("{{scheme}}://{{host_slot_a}}/") for item in folder["item"])


def test_every_language_is_compared_with_the_english_keys(tmp_path) -> None:
    [folder] = make_collection.build(_evidence(tmp_path))["item"]
    scripts = _scripts(folder)

    assert [item["name"] for item in folder["item"]][0] == "lang_en"
    assert "pm.collectionVariables.set(\"en_keys_slot_a\"" in scripts["lang_en"]
    for code in LANGUAGES[1:]:
        assert "pm.collectionVariables.get(\"en_keys_slot_a\")" in scripts[f"lang_{code}"], code
        assert "every English key" in scripts[f"lang_{code}"]


def test_the_collection_says_how_to_run_it_and_which_requests_were_already_refused(tmp_path) -> None:
    collection = make_collection.build(_evidence(tmp_path))
    text = collection["info"]["description"]
    assert "newman run" in text and "--delay-request 2000" in text and "--env-var" in text and "GET only" in text
    [folder] = collection["item"]
    said = {item["name"]: item["request"].get("description", "") for item in folder["item"]}
    assert "403" in said["lang_hy"] and "403" in said["asset bonus-intro/a.avif"]
    assert "403" not in said["lang_en"]


def test_the_english_keys_of_a_former_run_are_dropped_before_this_run_stores_its_own(tmp_path) -> None:
    [folder] = make_collection.build(_evidence(tmp_path))["item"]

    english = _scripts(folder)["lang_en"]
    assert english.index('pm.collectionVariables.unset("en_keys_slot_a")') < english.index('pm.collectionVariables.set("en_keys_slot_a"')


def test_a_file_is_served_in_time_and_as_what_it_is(tmp_path) -> None:
    scripts = _scripts(make_collection.build(_evidence(tmp_path))["item"][0])

    assert all("responseTime).to.be.below(5000)" in script for name, script in scripts.items() if name != "a language that does not exist")
    assert "application\\/json" in scripts["lang_es"] and "application\\/json" in scripts["lang_en"]


def test_the_money_screen_texts_are_not_left_in_english(tmp_path) -> None:
    scripts = _scripts(make_collection.build(_evidence(tmp_path))["item"][0])

    assert "GAMBLE_" in scripts["lang_es"] and "en_texts_slot_a" in scripts["lang_es"]
    assert "en_texts_slot_a" in scripts["lang_en"]


def test_a_language_the_game_does_not_offer_is_not_served(tmp_path) -> None:
    collection = make_collection.build(_evidence(tmp_path))

    item = next(i for i in collection["item"][0]["item"] if i["name"] == "a language that does not exist")

    assert _resolved(collection, item["request"]["url"]).endswith("/translations/lang_zz.json")
    assert "oneOf([403, 404])" in "\n".join(item["event"][0]["script"]["exec"])

