"""Every balance a game may write is read back exactly: separators of the demo's languages, big and small values."""

import sys
from decimal import Decimal
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_lang_numbers  # noqa: E402
from check_balance_display import SHOWN, amount  # noqa: E402

# (group separator, decimal mark): en, es, uk and ru with a no-break space, a narrow one, a plain one, no grouping.
FORMATS = ((",", "."), (".", ","), ("\u00a0", ","), ("\u202f", ","), (" ", "."), ("", "."), ("", ","))
money = st.decimals(min_value=0, max_value=Decimal("999999999.99"), places=2)


def written(value: Decimal, group: str, mark: str) -> str:
    whole, _, cents = f"{value:,.2f}".partition(".")
    return whole.replace(",", group) + mark + cents


@given(money, st.sampled_from(FORMATS))
def test_a_balance_on_screen_is_read_back_exactly(value: Decimal, style: tuple) -> None:
    text = written(value, *style)
    assert [amount(found) for found in SHOWN.findall(f"- text: balance {text} USD")] == [value]


@given(st.integers(min_value=1000, max_value=10**9), st.sampled_from((",", ".", "\u00a0", "\u202f", " ")))
def test_a_grouped_number_of_a_translation_is_one_number(value: int, group: str) -> None:
    assert check_lang_numbers.numbers(f"up to {value:,}".replace(",", group)) == {str(value)}
