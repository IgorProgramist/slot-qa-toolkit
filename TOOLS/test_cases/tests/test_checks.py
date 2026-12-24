"""The checks of TOOLS/test_cases on small made-up slots: what each one calls pass, fail, not_applicable and not_run."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_balance_chain  # noqa: E402
import check_balance_display  # noqa: E402
import check_bet_limits  # noqa: E402
import check_bonus_pair  # noqa: E402
import check_chance_numbers  # noqa: E402
import check_gamble_offer  # noqa: E402
import check_holdwin  # noqa: E402
import check_lang_keys  # noqa: E402
import check_lang_numbers  # noqa: E402
import check_missed_wins  # noqa: E402
import check_round_rules  # noqa: E402
import check_rtp  # noqa: E402
import check_wild_multiplier  # noqa: E402
import check_files_missing  # noqa: E402
import check_gamble_text  # noqa: E402
import check_grammar_known  # noqa: E402
import check_lang_files  # noqa: E402
import check_paytable_text  # noqa: E402
import kit  # noqa: E402
import run_all  # noqa: E402
from common.verdicts import Verdict  # noqa: E402


def make(tmp_path: Path, langs: dict | None = None, errors: str | None = None, frames: bool = True) -> kit.Slot:
    lang = tmp_path / "05_TESTING" / "real_samples" / "lang" / "slot_x"
    lang.mkdir(parents=True, exist_ok=True)
    for code, texts in (langs or {}).items():
        (lang / f"lang_{code}.json").write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    run = tmp_path / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence" / "slot_x" / "2026-12-22_live"
    run.mkdir(parents=True, exist_ok=True)
    if frames:
        (run / "frames.jsonl").write_text("", encoding="utf-8")
    if errors is not None:
        (run / "http_errors.txt").write_text(errors, encoding="utf-8")
    return kit.Slot("slot_x", tmp_path)


def test_a_missing_asset_fails_and_a_missing_language_is_left_to_the_language_check(tmp_path) -> None:
    slot = make(tmp_path, errors="403 cdn.test/assets/a.avif\n403 cdn.test/assets/a.avif\n403 cdn.test/translations/lang_hy.json\n")
    result = check_files_missing.check(slot)
    assert result.status == "fail" and "1 " in result.fact and result.evidence.endswith("http_errors.txt")


def test_a_recorded_slot_without_errors_passes_and_an_unrecorded_one_is_not_run(tmp_path) -> None:
    slot = make(tmp_path)
    next(tmp_path.rglob("frames.jsonl")).write_text("x\n", encoding="utf-8")
    assert check_files_missing.check(slot).status == "pass"
    assert check_files_missing.check(kit.Slot("slot_none", tmp_path)).status == "not_run"


def test_an_offered_language_without_its_file_fails(tmp_path) -> None:
    some = {code: {"A": "a"} for code in kit.OFFERED if code != "hy"}
    result = check_lang_files.check(make(tmp_path, some))
    assert result.status == "fail" and "hy" in result.fact
    assert check_lang_files.check(make(tmp_path, {"hy": {"A": "a"}})).status == "pass"


def test_a_known_wrong_phrase_is_found_in_its_language(tmp_path) -> None:
    result = check_grammar_known.check(make(tmp_path, {"en": {"K": "a"}, "es": {"K": "Se unen las tres calcetines."}}))
    assert result.status == "fail" and "es" in result.fact
    assert check_grammar_known.check(make(tmp_path, {"es": {"K": "los tres calcetines"}, "uk": {"K": "добре"}})).status == "pass"


def test_a_rule_that_forbids_gambling_must_forbid_it_in_every_language(tmp_path) -> None:
    en = {"R": "Bought bonuses are not gambled."}
    result = check_gamble_text.check(make(tmp_path, {"en": en, "es": {"R": "Al terminar se puede doblar."}}))
    assert result.status == "fail" and "es:R" in result.fact
    assert check_gamble_text.check(make(tmp_path, {"en": en, "es": {"R": "Los bonos no se arriesgan."}})).status == "pass"
    assert check_gamble_text.check(make(tmp_path, {"en": {"R": "Wild pays."}, "es": {"R": "Wild paga."}})).status == "not_applicable"


def test_two_different_numbers_for_the_bonus_chance_fail(tmp_path) -> None:
    two = {"ANTE_HINT": "Both bonuses 2.25× more often", "PT_ANTE_2": "Both trigger 2× more often."}
    result = check_chance_numbers.check(make(tmp_path, {"en": two}))
    assert result.status == "fail" and "2.25" in result.fact
    one = {"ANTE_HINT": "Both bonuses 2× more often", "START": "2× chance to trigger the bonus."}
    assert check_chance_numbers.check(make(tmp_path, {"en": one})).status == "not_run"  # the button is a picture
    assert check_chance_numbers.check(make(tmp_path, {"en": {"A": "Wild pays."}})).status == "not_applicable"


@pytest.mark.parametrize("minimum, status", [(2, "pass"), (3, "fail")])
def test_pays_from_two_is_compared_with_the_paytable(tmp_path, monkeypatch, minimum, status) -> None:
    slot = make(tmp_path, {"en": {"HOW": "Three or more pay; Goddess pays from two.", "SYM_H1": "Goddess"}})
    monkeypatch.setattr(check_paytable_text, "paytable", lambda s: {"H1": {minimum: 1, 5: 9}})
    assert check_paytable_text.check(slot).status == status


def test_run_all_writes_one_row_per_slot_and_check(tmp_path) -> None:
    make(tmp_path, {"en": {"A": "a"}})
    out = run_all.run([kit.Slot("slot_x", tmp_path)], tmp_path / "results.csv")
    rows = out.read_text(encoding="utf-8-sig").splitlines()
    assert rows[0] == "slot,check,bug,status,fact,evidence" and len(rows) == 1 + len(run_all.CHECKS)


def test_one_broken_file_leaves_the_other_rows_standing(tmp_path) -> None:
    make(tmp_path, {"en": {"A": "a"}})
    broken = tmp_path / "05_TESTING" / "real_samples" / "lang" / "slot_x" / "lang_es.json"
    broken.write_text("{not json", encoding="utf-8")
    out = run_all.run([kit.Slot("slot_x", tmp_path)], tmp_path / "results.csv")
    text = out.read_text(encoding="utf-8-sig")
    assert len(text.splitlines()) == 1 + len(run_all.CHECKS) and "JSONDecodeError" in text


def test_an_empty_language_file_is_not_a_language(tmp_path) -> None:
    langs = {code: {"A": "a"} for code in kit.OFFERED} | {"hy": {}}
    result = check_lang_files.check(make(tmp_path, langs))
    assert result.status == "fail" and "hy" in result.fact


def test_a_wrong_phrase_is_found_whatever_its_capitals(tmp_path) -> None:
    result = check_grammar_known.check(make(tmp_path, {"es": {"K": "ESAS CALCETINES caen."}}))
    assert result.status == "fail"


@pytest.mark.parametrize("sign", ["x", " times"])
def test_a_chance_written_without_the_sign_is_read(tmp_path, sign) -> None:
    two = {"A": f"Bonuses 2.25{sign} more often", "B": "Both trigger 2× more often."}
    assert check_chance_numbers.check(make(tmp_path, {"en": two})).status == "fail"


def test_pays_from_just_two_and_a_zero_row_are_read(tmp_path, monkeypatch) -> None:
    slot = make(tmp_path, {"en": {"HOW": "Goddess pays from just two.", "SYM_H1": "Goddess"}})
    monkeypatch.setattr(check_paytable_text, "paytable", lambda s: {"H1": {1: 0, 2: 1, 5: 9}})
    assert check_paytable_text.check(slot).status == "pass"


# ---- F02 Task 2: checks that say what they decided, on real recordings with one field spoiled at a time ----

SAMPLES = Path(__file__).resolve().parents[3] / "05_TESTING" / "real_samples"
MILK = (SAMPLES / "frames_milk_runners_2026-12-21.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
GLIFO = (SAMPLES / "frames_glifo_freespins_2026-12-22.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)


def rewrite(lines: list[str], event: str, change) -> list[str]:
    """The recording with `change(data)` applied to every answer of `event` from the server."""
    out = []
    for line in lines:
        frame = json.loads(line)
        payload = frame["payload"]
        if frame["dir"] == "in" and payload.startswith("43/slot,") and f'"event":"{event}"' in payload:
            head, body = payload.split("[", 1)
            answer = json.loads("[" + body)
            change(answer[0]["data"])
            frame["payload"] = head + json.dumps(answer, separators=(",", ":"))
            line = json.dumps(frame) + "\n"
        out.append(line)
    return out


def recorded(tmp_path: Path, lines: list[str], langs: dict | None = None, aria: str | None = None) -> kit.Slot:
    slot = make(tmp_path, langs, frames=False)
    run = tmp_path / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence" / "slot_x" / "2026-12-22_live"
    (run / "frames.jsonl").write_text("".join(lines), encoding="utf-8")
    if aria is not None:
        (run / "aria_snapshot.txt").write_text(aria, encoding="utf-8")
    return slot


def setting(path: tuple, value):
    def change(data: dict) -> None:
        node = data
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return change


def status_of(check, tmp_path: Path, lines: list[str], **kwargs) -> kit.Result:
    return check.check(recorded(tmp_path, lines, **kwargs))


def test_a_missing_key_fails(tmp_path) -> None:
    en = {"A": "a", "B": "b"}
    result = check_lang_keys.check(make(tmp_path, {"en": en, "es": {"A": "a"}}))
    assert result.status == "fail" and "es 1 of 2" in result.fact
    assert check_lang_keys.check(make(tmp_path / "full", {"en": en, "es": en})).status == "pass"
    assert check_lang_keys.check(make(tmp_path / "none")).status == "not_run"


def test_round_rules_count_what_they_decided(tmp_path) -> None:
    result = status_of(check_round_rules, tmp_path, MILK)
    assert result.status == "pass" and " of " in result.fact and result.evidence.endswith("evidence/slot_x")
    spoiled = rewrite(MILK, "spin", setting(("stake",), 5.0))
    result = status_of(check_round_rules, tmp_path / "bad", spoiled)
    assert result.status == "fail" and "RJ-3b" in result.fact


def test_no_computed_rows_is_not_run(tmp_path) -> None:
    lines = MILK[: next(i for i, line in enumerate(MILK) if '\\"spin\\"' in line or '"spin"' in line)]
    assert status_of(check_round_rules, tmp_path, lines).status == "not_run"


def test_a_bet_outside_the_limits_fails(tmp_path) -> None:
    result = status_of(check_bet_limits, tmp_path, MILK)
    assert result.status == "pass" and "min 0.1 not seen" in result.fact
    result = status_of(check_bet_limits, tmp_path / "bad", rewrite(MILK, "spin", setting(("bet",), 20.0)))
    assert result.status == "fail" and "20" in result.fact


def test_the_balance_chain_passes_and_fails_on_the_recording(tmp_path) -> None:
    result = status_of(check_balance_chain, tmp_path, MILK)
    assert result.status == "pass" and " of " in result.fact
    spoiled = rewrite(MILK, "spin", setting(("player", "balance"), 20000.0))
    assert status_of(check_balance_chain, tmp_path / "bad", spoiled).status == "fail"


def test_missed_wins_passes_and_fails_on_the_recording(tmp_path) -> None:
    result = status_of(check_missed_wins, tmp_path, MILK)
    assert result.status == "pass" and "1 of 1" in result.fact

    def forget(data: dict) -> None:
        data["round"]["state"] = [step for step in data["round"]["state"] if step["type"] != "winInfo"]

    assert status_of(check_missed_wins, tmp_path / "bad", rewrite(MILK, "spin", forget)).status == "fail"


@pytest.mark.parametrize(("bad", "under", "unjudged", "status"),
                         [(0, 0, 0, "pass"), (1, 0, 0, "fail"), (0, 1, 0, "fail"), (0, 0, 3, "not_run")])
def test_wild_multiplier_reports_what_the_recount_says(tmp_path, monkeypatch, bad, under, unjudged, status) -> None:
    stats = {"bonuses": 1, "bonus_bad": bad, "wins": 3, "wins_bad": bad, "overpaid": "0.50" if bad else "0",
             "under": under, "unjudged": unjudged}
    monkeypatch.setattr(check_wild_multiplier, "_bonus_stats", lambda frames: stats)
    result = status_of(check_wild_multiplier, tmp_path, GLIFO)
    assert result.status == status


def test_the_recount_counts_underpayment_and_what_it_could_not_judge(monkeypatch) -> None:
    import full

    rows = [SimpleNamespace(verdict=Verdict.MISMATCH, expected="1.0", actual="0.5"),
            SimpleNamespace(verdict=Verdict.NOT_OBSERVED, expected="", actual="")]
    monkeypatch.setattr(full, "read_initial_data", lambda path: {})
    monkeypatch.setattr(full, "parse_initial_state", lambda data: None)
    monkeypatch.setattr(full, "_spins", lambda path: ["spin"])
    monkeypatch.setattr(full, "_state", lambda spin: [{"type": "freeSpinTrigger"}])
    monkeypatch.setattr(full, "check_observed_wins", lambda spins, config: rows)

    stats = full._bonus_stats([Path("x")])

    assert (stats["under"], stats["unjudged"], stats["wins_bad"]) == (1, 1, 0)


def test_respins_that_count_wrong_fail(tmp_path) -> None:
    def holdwin(left: int):
        def change(data: dict) -> None:
            data["round"]["state"] += [{"type": "holdWinTrigger"}, {"type": "holdWinStart", "respins": 3},
                                       {"type": "respin", "respins": left, "landed": []},
                                       {"type": "respin", "respins": left - 1, "landed": []},
                                       {"type": "respin", "respins": 0, "landed": []}]

        return change

    def has_holdwin(data: dict) -> None:
        data["game"]["settings"]["bonusGames"].append({"kind": "holdWin"})

    with_bonus = rewrite(MILK, "initial_state", has_holdwin)
    assert status_of(check_holdwin, tmp_path, rewrite(with_bonus, "spin", holdwin(2))).status == "pass"
    assert status_of(check_holdwin, tmp_path / "bad", rewrite(with_bonus, "spin", holdwin(3))).status == "fail"
    assert status_of(check_holdwin, tmp_path / "quiet", with_bonus).status == "not_run"
    assert status_of(check_holdwin, tmp_path / "none", MILK).status == "not_applicable"

    def no_counter(data: dict) -> None:
        data["round"]["state"] += [{"type": "holdWinTrigger"}, {"type": "holdWinStart", "respins": 3}]

    assert status_of(check_holdwin, tmp_path / "blind", rewrite(with_bonus, "spin", no_counter)).status == "not_run"


def test_an_rtp_that_differs_between_two_places_fails(tmp_path) -> None:
    assert status_of(check_rtp, tmp_path, MILK).status == "pass"
    spoiled = rewrite(MILK, "initial_state", setting(("game", "settings", "rtp"), 0.95))
    assert status_of(check_rtp, tmp_path / "bad", spoiled).status == "fail"
    said = {"en": {"PT_INFO_RTP": "The RTP of this game is 95%."}}
    result = status_of(check_rtp, tmp_path / "text", MILK, langs=said)
    assert result.status == "fail" and "95" in result.fact


def test_a_number_that_changes_in_translation_fails(tmp_path) -> None:
    en = {"A": "Up to {n} steps, 3 coins, 1,000x the bet, 2.5 times."}
    good = {"A": "Hasta {n} pasos, 3 monedas, 1 000x, 2,5 veces."}
    assert check_lang_numbers.check(make(tmp_path, {"en": en, "es": good})).status == "pass"
    bad = {"A": "Hasta {n} pasos, 2 monedas, 1.000x, 2,5 veces."}
    result = check_lang_numbers.check(make(tmp_path / "bad", {"en": en, "es": bad}))
    assert result.status == "fail" and "es:A" in result.fact and "3" in result.fact
    assert check_lang_numbers.check(make(tmp_path / "words", {"en": {"A": "Wild pays."}})).status == "not_run"


def test_gamble_offered_where_the_rules_promise_it(tmp_path) -> None:
    result = status_of(check_gamble_offer, tmp_path, MILK)
    assert result.status == "pass" and "1 of 1" in result.fact
    gone = rewrite(MILK, "spin", lambda data: data.pop("gamble"))
    assert status_of(check_gamble_offer, tmp_path / "gone", gone).status == "fail"
    bought = rewrite(MILK, "spin", setting(("mode",), "buy_x"))
    assert status_of(check_gamble_offer, tmp_path / "bought", bought).status == "fail"
    off = rewrite(gone, "initial_state", setting(("game", "gambleEnabled"), False))
    assert status_of(check_gamble_offer, tmp_path / "off", off).status == "not_applicable"


def test_a_paid_natural_bonus_without_a_gamble_fails_only_after_a_paying_line(tmp_path) -> None:
    def bonus(paying_line: bool):
        def change(data: dict) -> None:
            state = data["round"]["state"]
            if not paying_line:
                state[:] = [step for step in state if step["type"] != "winInfo"]
            state.append({"type": "freeSpinTrigger"})
            data.pop("gamble")

        return change

    result = status_of(check_gamble_offer, tmp_path, rewrite(MILK, "spin", bonus(True)))
    assert result.status == "fail" and "free spins" in result.fact
    assert status_of(check_gamble_offer, tmp_path / "scatter", rewrite(MILK, "spin", bonus(False))).status == "not_run"


def test_the_screen_shows_only_balances_the_server_stated(tmp_path) -> None:
    shown = "- text: Balance 25,000.65 USD Win 0.10 USD\n- text: SALDO 25,000.75 USD GANANCIA 0.10 USD\n"
    result = status_of(check_balance_display, tmp_path, MILK, aria=shown)
    assert result.status == "pass" and "2 of 2" in result.fact
    wrong = "- text: Balance 24,999 USD Win 0.10 USD\n"
    assert status_of(check_balance_display, tmp_path / "bad", MILK, aria=wrong).status == "fail"
    assert status_of(check_balance_display, tmp_path / "none", MILK).status == "not_run"


def test_a_zero_shown_while_the_game_loads_is_not_a_balance(tmp_path) -> None:
    loading = "- text: Balance 0 USD Win 0 USD\n"
    assert status_of(check_balance_display, tmp_path, MILK, aria=loading).status == "not_run"
    shown = loading + "- text: Balance 25,000.65 USD Win 0.10 USD\n"
    result = status_of(check_balance_display, tmp_path / "then", MILK, aria=shown)
    assert result.status == "pass" and "1 of 1" in result.fact


def test_a_small_number_written_as_a_word_is_counted_and_not_failed(tmp_path) -> None:
    en = {"A": "Appears only on reel 1.", "B": "Pays the 3-of-a-kind value.", "C": "Wins up to 5000x."}
    words = {"A": "Только на первом барабане.", "B": "Paga el valor del trío.", "C": "Hasta 5000x."}
    result = check_lang_numbers.check(make(tmp_path, {"en": en, "es": words}))
    assert result.status == "pass" and "2" in result.fact and "word" in result.fact
    lost = words | {"C": "Hasta mucho."}
    result = check_lang_numbers.check(make(tmp_path / "big", {"en": en, "es": lost}))
    assert result.status == "fail" and "es:C" in result.fact and "es:A" not in result.fact


def test_every_bonus_has_its_end(tmp_path) -> None:
    result = status_of(check_bonus_pair, tmp_path, GLIFO)
    assert result.status == "pass" and "1 of 1" in result.fact

    def cut(data: dict) -> None:
        data["round"]["state"] = [step for step in data["round"]["state"] if step["type"] != "freeSpinEnd"]

    assert status_of(check_bonus_pair, tmp_path / "bad", rewrite(GLIFO, "spin", cut)).status == "fail"
    assert status_of(check_bonus_pair, tmp_path / "quiet", MILK).status == "not_run"


@pytest.mark.parametrize(("text", "status"), [
    ("Wild, Wild, Milk pays as Goddess for 3.", "pass"),
    ("Wild, Wild, Milk pays as Goddess × 4 ({l1x4}× the bet).", "fail"),
    ("Goddess pays as well from column two onwards.", "not_run"),
])
def test_pays_as_x_for_n_is_read(tmp_path, monkeypatch, text, status) -> None:
    slot = make(tmp_path, {"en": {"HOW": text, "SYM_H1": "Goddess"}})
    monkeypatch.setattr(check_paytable_text, "paytable", lambda s: {"H1": {3: 1, 5: 9}})
    assert check_paytable_text.check(slot).status == status


def test_a_config_that_cannot_be_parsed_is_not_run_and_named(tmp_path) -> None:
    lines = rewrite(MILK, "initial_state", lambda data: data["game"].pop("betLimits"))
    result = kit.safe(check_bet_limits.check, recorded(tmp_path, lines))
    assert result.status == "not_run" and "ConfigError" in result.fact


def test_runs_of_the_queue_and_the_retest_are_read_too(tmp_path) -> None:
    make(tmp_path)
    for folder in ("05_TESTING/all_slots_2026-12-23/slot_x/2026-12-23_spins",
                   "05_TESTING/retest_2026-12-23/runs/slot_x/2026-12-23_bug"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "frames.jsonl").write_text("x", encoding="utf-8")

    assert [run.name for run in kit.Slot("slot_x", tmp_path).runs] == ["2026-12-22_live", "2026-12-23_bug", "2026-12-23_spins"]


def test_run_all_writes_the_stamp(tmp_path) -> None:
    recorded(tmp_path, MILK, langs={"en": {"A": "a"}})
    out = run_all.run([kit.Slot("slot_x", tmp_path)], tmp_path / "out" / "results.csv")

    meta = json.loads((out.parent / "results_meta.json").read_text(encoding="utf-8"))
    assert meta["recordings"] == 1 and meta["commit"] and meta["time"].startswith("20")
    assert set(meta["checks"]) == {check.__name__ for check in run_all.CHECKS}
    assert all(sum(counts.values()) == 1 for counts in meta["checks"].values())


def test_a_balance_written_in_capitals_or_another_alphabet_is_read(tmp_path) -> None:
    shown = "- text: БАЛАНС 25,000.65 USD ВИГРАШ 0.10 USD\n- text: ՀԱՇՎԵԿՇԻՌ 25,000.75 USD\n"
    result = status_of(check_balance_display, tmp_path, MILK, aria=shown)
    assert result.status == "pass" and "2 of 2" in result.fact


def test_each_slot_with_refused_files_names_its_own_bug(tmp_path) -> None:
    named = {}
    for name in ("slot_milk", "slot_halloween_coin", "slot_other"):
        run = tmp_path / name / "06_DEPLOYMENT" / "TECHNICAL_ASSIMENT" / "evidence" / name / "2026-12-22_live"
        run.mkdir(parents=True)
        (run / "frames.jsonl").write_text("{}\n", encoding="utf-8")
        (run / "http_errors.txt").write_text("403 cdn.test/assets/a.webp\n", encoding="utf-8")
        result = check_files_missing.check(kit.Slot(name, tmp_path / name))
        named[name] = (result.status, result.bug or check_files_missing.BUG)

    assert named == {"slot_milk": ("fail", "BUG-01"), "slot_halloween_coin": ("fail", "BUG-08"), "slot_other": ("fail", "NEW")}


def test_a_failed_empty_run_is_not_a_clean_recording(tmp_path) -> None:
    assert check_files_missing.check(make(tmp_path)).status == "not_run"  # make() leaves frames.jsonl empty
    assert check_files_missing.check(make(tmp_path / "bad", errors="403 cdn.test/assets/a.avif")).status == "fail"


def test_a_screen_left_at_an_old_balance_after_the_round_fails(tmp_path) -> None:
    over = "## round over\n- text: Balance {} USD Win 0.10 USD\n"
    stale = status_of(check_balance_display, tmp_path, MILK, aria=over.format("25,001.15"))  # stated, but before the spin
    assert stale.status == "fail" and "round" in stale.fact
    assert status_of(check_balance_display, tmp_path / "ok", MILK, aria=over.format("25,000.75")).status == "pass"


def test_a_check_with_nothing_compared_is_not_run(tmp_path) -> None:
    ban = {"R": "Bought bonuses are not gambled."}
    assert check_gamble_text.check(make(tmp_path, {"en": ban})).status == "not_run"
    other = {"en": {"A": "Wins up to 5000x."}, "es": {"B": "nada"}}
    assert check_lang_numbers.check(make(tmp_path / "n", other)).status == "not_run"

