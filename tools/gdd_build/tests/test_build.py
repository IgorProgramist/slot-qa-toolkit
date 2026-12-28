"""GDD page: every number comes from initial_state (AC1), nothing invented (AC2), one offline file (AC5)."""

import json

import pytest

from gdd_build import build

DATA = {
    "game": {
        "game": "slot_demo",
        "title": "Demo <Slot>",
        "currency": "USD",
        "gambleEnabled": False,
        "modes": [{"name": "base", "cost": 1.0, "maxBet": 10.0}, {"name": "bonus", "cost": 15.0, "maxBet": 8.33}],
        "math": {"model": "3x3_5_lines", "version": "0.2.0", "build": "abc", "volatility": "medium", "rtp": 0.96},
        "betLimits": {"minBet": 0.1, "maxBet": 10.0, "step": 0.1, "maxWin": 10000.0, "defaultBet": 0.5},
        "config": {"coinSkins": {"MINI": 25, "GRAND": 500}},
        "settings": {
            "grid": {"reels": 3, "rows": [3, 3, 3]},
            "maxMultiplier": 1000.0,
            "paylines": [[1, 1, 1], [0, 1, 2]],
            "ways": None,
            "symbols": [{"id": "H1", "roles": []}, {"id": "W", "roles": ["wild"]}],
            "paytable": {"H1": {"3": 10}, "L1": {"2": 0.2, "3": 1}},
            "bonusGames": [{"kind": "freeSpins", "spins": {"3": 8}, "retrigger": {"2": 3}, "buy": [{"mode": "bonus", "cost": 15.0}]}],
        },
    }
}


def test_passport_takes_every_number_from_the_config():
    rows = dict(build.passport(DATA["game"]))
    assert rows["RTP"] == "96%"
    assert rows["Сітка"] == "3 барабани × 3 ряди"
    assert rows["Лінії"] == "2"
    assert rows["Ставка"] == "0.10 – 10.00 USD (крок 0.10, за замовчуванням 0.50)"
    assert rows["Максимальний виграш"] == "1000× ставки (10 000.00 USD)"


def test_a_ways_slot_shows_ways_not_lines():
    game = json.loads(json.dumps(DATA["game"]))
    game["settings"]["ways"], game["settings"]["paylines"] = 256, None
    rows = dict(build.passport(game))
    assert rows["Способи виграшу"] == "256"
    assert "Лінії" not in rows


def test_a_slot_without_a_grid_does_not_get_an_invented_one():
    game = json.loads(json.dumps(DATA["game"]))
    game["settings"]["grid"] = None
    assert "Сітка" not in dict(build.passport(game))


def test_a_line_picture_marks_one_cell_per_reel():
    svg = build.line_svg([3, 3, 3], [0, 1, 2])
    assert svg.count("<rect") == 9
    assert svg.count('class="hit"') == 3


def test_the_paytable_gives_multiplier_and_money_at_the_default_bet():
    rows = build.paytable_rows(DATA["game"], {"H1": "Goddess"}, factor=1.0)
    assert rows[0] == ("Goddess (H1)", {"3": "10× (5.00)"})
    assert rows[1] == ("L1", {"2": "0.2× (0.10)", "3": "1× (0.50)"})


def test_the_line_factor_of_the_slot_multiplies_the_money():
    assert build.paytable_rows(DATA["game"], {}, factor=2.0)[0][1]["3"] == "10× (10.00)"


def test_modes_show_the_price_at_the_default_bet():
    assert build.mode_rows(DATA["game"])[1] == ("Купівля Free spins", "15×", "7.50 USD", "8.33 USD")


def test_the_page_is_one_offline_file_with_a_tab_per_slot():
    content = {"intro": ["Загальне."], "slots": {"slot_demo": {"about": "Опис.", "features": [["Wild", "Замінює."]], "questions": ["Чому?"]}}}
    html = build.render([{"slot": "slot_demo", "game": DATA["game"], "names": {}, "factor": 1.0, "images": [], "checked": []}], content)
    assert 'data-tab="slot_demo"' in html and 'id="slot_demo"' in html
    assert "Demo &lt;Slot&gt;" in html and "Demo <Slot>" not in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "") and "https://" not in html
    assert "8 фріспінів" in html and "GRAND" in html and "500×" in html


def test_the_written_texts_have_no_comma_before_i():
    content = json.loads(build.CONTENT.read_text(encoding="utf-8"))
    assert ", і " not in json.dumps(content, ensure_ascii=False)


def test_slots_of_one_family_share_its_mechanics():
    content = {"families": {"coins": {"features": [["Hold and Win", "3 монети."]], "questions": ["Спільне?"]}}}
    text = build.slot_text(content, {"family": "coins", "features": [["Власне", "Тільки тут."]], "questions": ["Своє?"]})
    assert text["features"] == [["Hold and Win", "3 монети."], ["Власне", "Тільки тут."]]
    assert text["questions"] == ["Спільне?", "Своє?"]


def test_a_picture_pattern_takes_the_last_match_and_says_when_there_is_none(tmp_path):
    (tmp_path / "a_round_over.png").write_bytes(b"1")
    (tmp_path / "b_round_over.png").write_bytes(b"2")
    assert build.pick(tmp_path, "*_round_over.png").name == "b_round_over.png"
    with pytest.raises(FileNotFoundError):
        build.pick(tmp_path, "missing*.png")


def test_the_line_factor_is_the_one_the_rounds_carry_most_often(tmp_path):
    frames = tmp_path / "frames.jsonl"
    frames.write_text('{"lineMultiplier":2.0} {\\"lineMultiplier\\": 2.0} {"lineMultiplier":1}', encoding="utf-8")
    assert build._line_factor([frames]) == 2.0
    assert build._line_factor([]) is None


def test_a_picture_is_put_inside_the_page(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    Image.new("RGB", (2000, 1000), "red").save(tmp_path / "a.png")
    assert build._picture(tmp_path / "a.png").startswith("data:image/jpeg;base64,")


def test_the_whole_build_reads_recordings_and_writes_the_page(tmp_path, monkeypatch):
    fixture = build.BASE / "tools/testdata/testing" / "real_samples" / "frames_milk_runners_2026-12-21.jsonl"
    run = tmp_path / "evidence" / "slot_milk" / "run"
    run.mkdir(parents=True)
    (run / "frames.jsonl").write_bytes(fixture.read_bytes())
    base = tmp_path / "base" / "tools/testdata/testing" / "real_samples"
    base.mkdir(parents=True)
    (base / "slot_inventory.csv").write_text("slot\nslot_milk\n", encoding="utf-8")
    bug = {"id": "BUG-X", "severity": "Low", "title": "Тестовий"}
    (tmp_path / "report_content.json").write_text(json.dumps({"bugs": [bug]}), encoding="utf-8")
    (tmp_path / "content.json").write_text(json.dumps({"intro": [], "slots": {"slot_milk": {"bugs": ["BUG-X"]}}}), encoding="utf-8")
    for name, value in (("BASE", tmp_path / "base"), ("EVIDENCE", tmp_path / "evidence"), ("REPORTS", tmp_path),
                        ("CONTENT", tmp_path / "content.json"), ("OUT", tmp_path / "gdd.html")):
        monkeypatch.setattr(build, name, value)
    assert build.main() == 0
    page = (tmp_path / "gdd.html").read_text(encoding="utf-8")
    assert "Milk Runners" in page and "BUG-X" in page and "Записаних раундів" in page


def test_a_slot_with_no_recording_stops_the_build(tmp_path, monkeypatch):
    base = tmp_path / "tools/testdata/testing" / "real_samples"
    base.mkdir(parents=True)
    (base / "slot_inventory.csv").write_text("slot\nslot_none\n", encoding="utf-8")
    (tmp_path / "report_content.json").write_text('{"bugs": []}', encoding="utf-8")
    for name, value in (("BASE", tmp_path), ("EVIDENCE", tmp_path), ("REPORTS", tmp_path), ("OUT", tmp_path / "gdd.html")):
        monkeypatch.setattr(build, name, value)
    assert build.main() == 1
    assert not (tmp_path / "gdd.html").exists()


def _game(**settings):
    game = json.loads(json.dumps(DATA["game"]))
    game["settings"].update(settings)
    return game


def test_horizontal_reels_are_drawn_as_rows():
    svg = build.line_svg([3, 3, 3, 3, 3], [1, 1, 1, 1, 1], horizontal=True)
    assert 'width="42" height="70"' in svg
    assert svg.count('class="hit" x="15"') == 5


def test_horizontal_reels_are_named_in_the_passport():
    game = _game(grid={"reels": 5, "rows": [3, 3, 3, 3, 3]})
    assert dict(build.passport(game, {"horizontal_reels": True}))["Сітка"] == "5 горизонтальних барабанів × 3 позиції"
    assert dict(build.passport(game))["Сітка"] == "5 барабанів × 3 ряди"


def test_a_missing_value_is_never_printed_as_none():
    game = _game()
    game["math"]["volatility"], game["math"]["build"] = None, None
    rows = dict(build.passport(game))
    assert rows["Волатильність"] == "не вказана" and rows["Версія / збірка"] == "0.2.0 / не вказана"


def test_the_rules_text_fills_a_grid_the_config_does_not_give():
    rows = dict(build.passport(_game(grid=None, paylines=None), {"grid": "3 × 3", "lines": "1"}))
    assert rows["Сітка"] == "3 × 3 (з тексту правил)" and rows["Лінії"] == "1 (з тексту правил)"


def test_coin_sizes_are_not_called_jackpots():
    rows = dict(build._bonus_rows(DATA["game"]))
    assert "Монета MINI" in rows and not any("Джекпот" in name for name in rows)


def test_symbol_names_come_from_the_games_own_texts():
    assert build.symbol_names({"SYM_H1": "Goddess", "symbol.W": "Wild", "PT_X": "no"}) == {"H1": "Goddess", "W": "Wild"}


def test_an_unseen_line_factor_is_not_printed():
    record = {"slot": "s", "game": DATA["game"], "names": {}, "factor": None, "images": [], "checked": []}
    page = build.render([record], {"intro": [], "slots": {}})
    assert "множник лінії" not in page and "10× (5.00)" in page


def test_a_damaged_recording_is_named_and_not_counted(tmp_path, capsys):
    run = tmp_path / "run"
    run.mkdir()
    (run / "frames.jsonl").write_text('{"seq": 0', encoding="utf-8")
    rows = dict(build._checked([run / "frames.jsonl"], []))
    assert rows["Записаних раундів"] == "0"
    assert "skipped" in capsys.readouterr().out


def test_no_server_id_of_a_mode_reaches_the_page():
    names = ["base", "ante", "bonus", "holdwin", "bonus_standard", "bonus_premium", "bonus_luxury",
             "buy_S1", "buy_S2", "buy_S3", "buy_S123"]
    labels = [build.mode_label(name) for name in names]
    assert labels[:4] == ["Базовий спін", "Double Chance", "Купівля Free spins", "Купівля Hold and Win"]
    assert not any("_" in label or label in names for label in labels)
    assert build.mode_label("new_mode") == "new_mode"
    assert build.mode_rows(DATA["game"])[1][0] == "Купівля Free spins"
    assert "купівля: Купівля Free spins 15×" not in dict(build._bonus_rows(DATA["game"])).values()
    assert any("купівля: 15×" in value for _, value in build._bonus_rows(DATA["game"]))


def test_a_paytable_with_bare_codes_says_why():
    record = {"slot": "s", "game": DATA["game"], "names": {"H1": "Goddess"}, "factor": 1.0, "images": [], "checked": []}
    assert "гра не називає" in build.render([record], {"intro": [], "slots": {}})
    record["names"]["L1"] = "Horns"
    assert "гра не називає" not in build.render([record], {"intro": [], "slots": {}})
