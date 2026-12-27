"""F07 T6: a card says how the bug may be fixed and how to check the fix."""

from qa_tools.cards import card

BUG = {"id": "BUG-01", "severity": "Low", "title": "t", "steps": ["s"], "expected": "e", "actual": "a", "status": "st",
       "fix": "додати файли", "verify_fix": "повторити прогін"}


def test_the_card_holds_the_fix_and_the_check_of_the_fix() -> None:
    _, text = card(BUG, {})

    assert "**Припущення щодо виправлення:** додати файли" in text and "**Як перевірити фікс:** повторити прогін" in text
    assert text.index("Отримали") < text.index("Припущення") < text.index("Стан")


def test_a_bug_without_these_fields_has_no_empty_lines_for_them() -> None:
    _, text = card({key: value for key, value in BUG.items() if key not in ("fix", "verify_fix")}, {})

    assert "Припущення" not in text and "Як перевірити фікс" not in text and "**Стан:** st" in text
