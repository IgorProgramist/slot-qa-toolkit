"""F07 T9: the two blind spots the planted errors found: a small number gone without its word, a repeated word."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_grammar_known  # noqa: E402
import check_lang_numbers  # noqa: E402
from test_checks import make  # noqa: E402


@pytest.mark.parametrize("code, english, translated, status", [
    ("es", "Win 3 times.", "Gana tres veces.", "pass"),
    ("es", "A 3-of-a-kind pays.", "Paga el valor del trío.", "pass"),
    ("uk", "Appears only on reel 1.", "Лише на першому барабані.", "pass"),
    ("ru", "Appears only on reel 4.", "Только на четвёртом барабане.", "pass"),
    ("es", "Win 3 times.", "Gana veces.", "fail"),
    ("hy", "Win 3 times.", "Հաղթիր անգամ։", "fail"),
    ("es", "3 Scatters give 3 coins.", "3 Scatters dan monedas.", "fail"),
    ("es", "Odds are 50/50.", "La probabilidad es del 50 %.", "pass"),
    ("es", "Pays 25 and 40.", "Paga 40.", "fail"),
    ("es", "3 coins start it. Three jugs stay.", "Lo empiezan monedas. Quedan tres jarras.", "fail"),
])
def test_a_lost_number_passes_only_with_its_word(tmp_path, code, english, translated, status) -> None:
    assert check_lang_numbers.check(make(tmp_path, {"en": {"K": english}, code: {"K": translated}})).status == status


@pytest.mark.parametrize("translated, status", [
    ("Se unen los la de de calcetines.", "fail"),
    ("Шкарпетки та та подарунки.", "fail"),
    ("GATO GATO", "pass"),
    ("paso a paso, uno por uno", "pass"),
])
def test_a_repeated_word_is_a_slip(tmp_path, translated, status) -> None:
    assert check_grammar_known.check(make(tmp_path, {"es": {"K": translated}})).status == status
