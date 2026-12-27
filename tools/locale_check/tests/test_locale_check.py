import json
from pathlib import Path

from locale_check.check import check_locale, main

EN = {
    "rules.fs": "3 Scatters give {fs3} free spins, 4 give 15.",
    "rules.cap": "The maximum win is 1,000× the bet.",
    "ui.spin": "Press the Spin button",
    "ui.brand": "ATATA CLUB",
    "ui.gone": "Close",
}


def kinds(other: dict, language: str = "uk") -> set[tuple[str, str]]:
    return {(f.key, f.kind) for f in check_locale(EN, other, language)}


def test_a_sentence_that_disappeared_is_found():
    """BUG-04: the Spanish rules lost "bonus buys are not gambled" and nothing else looked wrong."""
    en = {"rules.buy": "The price is taken from the balance. The bonus follows the usual rules. Bonus buys are not gambled."}
    es = {"rules.buy": "El precio se descuenta del saldo. El bono no cambia las reglas."}

    assert ("rules.buy", "fewer sentences") in {(f.key, f.kind) for f in check_locale(en, es, "es")}


def test_a_lost_negation_is_found():
    en = {"a": "Free spins are not gambled.", "b": "The offer is only for one spin."}
    es = {"a": "Los giros gratis se pueden doblar.", "b": "La oferta es solo para un giro."}

    found = {(f.key, f.kind) for f in check_locale(en, es, "es")}

    assert ("a", "no negation") in found and ("b", "no negation") not in found


def test_a_language_without_a_word_list_reports_no_lost_negation():
    found = check_locale({"a": "This is not allowed."}, {"a": "Dies ist erlaubt."}, "de")

    assert "no negation" not in {f.kind for f in found}


def test_a_clean_translation_has_no_findings():
    uk = {"rules.fs": "3 скатери дають {fs3} фріспінів, 4 дають 15.", "rules.cap": "Максимальний виграш 1 000× ставки.",
          "ui.spin": "Натисніть кнопку Spin", "ui.brand": "ATATA CLUB", "ui.gone": "Закрити"}

    assert kinds(uk) == set()


def test_missing_extra_and_empty_keys():
    uk = {key: "текст" for key in ("ui.brand", "ui.extra")} | {"ui.spin": " "}

    assert {("rules.fs", "missing"), ("ui.gone", "missing"), ("ui.extra", "extra"), ("ui.spin", "empty")} <= kinds(uk)


def test_a_changed_number_or_placeholder_is_found():
    uk = dict(EN, **{"rules.fs": "3 скатери дають {fs4} фріспінів, 4 дають 12.", "rules.cap": "Максимум 100× ставки."})

    assert {("rules.fs", "placeholders"), ("rules.fs", "numbers"), ("rules.cap", "numbers")} <= kinds(uk)


def test_text_left_in_english_and_russian_letters_in_ukrainian():
    uk = dict(EN, **{"ui.gone": "Закрыть"})

    found = kinds(uk)

    assert ("ui.spin", "untranslated") in found and ("ui.gone", "russian letters") in found
    assert ("ui.brand", "untranslated") not in found  # a name in capitals stays


def test_double_or_edge_spaces():
    assert ("ui.gone", "spacing") in kinds(dict(EN, **{"ui.gone": "Закрити  вікно "}))


def test_the_cli_writes_the_findings_and_counts_them(tmp_path, capsys):
    (tmp_path / "lang_en.json").write_text(json.dumps(EN), encoding="utf-8")
    (tmp_path / "lang_es.json").write_text(json.dumps(dict(EN, **{"ui.gone": ""})), encoding="utf-8")

    assert main([str(tmp_path / "lang_en.json"), str(tmp_path / "lang_es.json"), str(tmp_path / "out.csv")]) == 0

    assert "ui.gone" in (tmp_path / "out.csv").read_text(encoding="utf-8-sig")
    assert "es: 5 keys" in capsys.readouterr().out


def test_a_file_not_named_lang_xx_is_refused_with_the_usage_line(tmp_path, capsys):
    (tmp_path / "en.json").write_text(json.dumps(EN), encoding="utf-8")

    assert main([str(tmp_path / "en.json"), str(tmp_path / "en.json"), str(tmp_path / "o.csv")]) == 2
    assert "usage:" in capsys.readouterr().err


def test_naming_a_value_twice_instead_of_it_is_not_a_placeholder_error():
    """Live case (Milk, es): "shows it turns into {symbol}" became "shows {symbol} turns into {symbol}"."""
    english = {"party": "Cargo: {symbol}. Each reel that shows it turns into {symbol}."}

    assert check_locale(english, {"party": "Carga: {symbol}. Cada rodillo que muestra {symbol} pasa a {symbol}."}, "es") == []


def test_a_small_number_written_as_a_word_is_not_a_changed_number():
    """The 2026-12-23 table: "reel 3" became "on the third reel" and counted as a lost number."""
    english = {"a": "Appears only on reel 3.", "b": "Pays 2x the bet.", "c": "3 Scatters give 15 free spins."}
    translated = {"a": "Лише на третьому барабані.", "b": "Платить ставку.", "c": "Три Scatter дають 16 фріспінів."}

    lost = {f.key for f in check_locale(english, translated, "uk") if f.kind == "numbers"}

    assert lost == {"b", "c"}  # a lost multiplier and another number stay findings


def test_twice_written_as_a_word_is_not_a_lost_number():
    """2026-12-23, Joker Coin Extra Row: the screen says "twice" in words in ru and uk; only a dropped one is a finding."""
    english = {"ABOUT": "Raises the bonus chance by 2× and more."}
    for language, text, flagged in (("ru", "Повышает шанс бонусной игры вдвое и больше.", False),
                                    ("uk", "Підвищує шанс бонусної гри вдвічі й більше.", False),
                                    ("ru", "Повышает шанс бонусной игры.", True)):
        kinds_found = {issue.kind for issue in check_locale(english, {"ABOUT": text}, language)}
        assert ("numbers" in kinds_found) is flagged, text
