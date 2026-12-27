"""Every slot's language files: found from the runs, fetched once, checked against English."""
import json
import urllib.error

from locale_check.all_slots import fetch, main, prefixes, summary


def _note(tmp_path, slot: str, run: str, text: str) -> None:
    folder = tmp_path / "evidence" / slot / run
    folder.mkdir(parents=True)
    (folder / "translations.txt").write_text(text, encoding="utf-8")


def test_the_address_of_each_slot_comes_from_its_own_runs(tmp_path):
    _note(tmp_path, "slot_a", "run1", "200 cdn-a.test/g/translations/lang_en.json\n")
    _note(tmp_path, "slot_b", "run1", "403 cdn-b.test/translations/lang_hy.json\n")

    assert prefixes(tmp_path / "evidence") == {"slot_a": "cdn-a.test/g/translations/", "slot_b": "cdn-b.test/translations/"}


def test_each_file_is_fetched_once_and_a_refusal_is_noted(tmp_path):
    asked, waits = [], []

    def get(url: str) -> tuple[int, bytes]:
        asked.append(url)
        return (403, b"") if url.endswith("lang_hy.json") else (200, b'{"a": "b"}')

    dest = tmp_path / "lang" / "slot_a"
    first = fetch("cdn.test/translations/", ["en", "hy"], dest, get=get, sleep=waits.append)
    again = fetch("cdn.test/translations/", ["en"], dest, get=get, sleep=waits.append)

    assert first == {"en": 200, "hy": 403} and again == {"en": "kept"}
    assert asked == ["https://cdn.test/translations/lang_en.json", "https://cdn.test/translations/lang_hy.json"]
    assert json.loads((dest / "lang_en.json").read_text(encoding="utf-8")) == {"a": "b"}
    assert not (dest / "lang_hy.json").exists() and len(waits) == 2


def test_a_page_that_answers_200_with_something_else_is_not_saved(tmp_path):
    result = fetch("cdn.test/t/", ["es"], tmp_path, get=lambda url: (200, b"<html>not found</html>"), sleep=lambda s: None)

    assert result == {"es": "not json"} and not (tmp_path / "lang_es.json").exists()


def test_a_rate_limit_stops_every_further_request(tmp_path, monkeypatch):
    asked = []
    _note(tmp_path, "slot_a", "run1", "200 cdn-a.test/translations/lang_en.json\n")
    _note(tmp_path, "slot_b", "run1", "200 cdn-b.test/translations/lang_en.json\n")
    monkeypatch.setattr("locale_check.all_slots._get", lambda url: (asked.append(url), (429, b""))[1])
    monkeypatch.setattr("time.sleep", lambda s: None)

    code = main(["--evidence", str(tmp_path / "evidence"), "--lang-root", str(tmp_path / "lang"), "--out", str(tmp_path / "t.csv")])

    assert code == 1 and len(asked) == 1


def test_a_network_error_is_noted_and_the_next_file_is_still_asked(tmp_path, monkeypatch):
    def broken(request, timeout):
        raise urllib.error.URLError("no such host")

    monkeypatch.setattr("urllib.request.urlopen", broken)

    assert fetch("cdn.test/t/", ["en", "es"], tmp_path, sleep=lambda s: None) == {"en": 0, "es": 0}


def test_the_table_counts_findings_per_slot_and_language(tmp_path):
    folder = tmp_path / "slot_a"
    folder.mkdir()
    (folder / "lang_en.json").write_text(json.dumps({"a": "Free spins are not gambled.", "b": "Close"}), encoding="utf-8")
    (folder / "lang_es.json").write_text(json.dumps({"a": "Los giros se doblan."}), encoding="utf-8")

    [row] = summary(tmp_path)
    assert row.pop("fetched")
    assert row == {"slot": "slot_a", "language": "es", "keys": 2, "missing": 1, "no negation": 1}
