"""Two GDD sections: bonuses as the recordings show them, and acceptance checks with numbers from the config."""

import json

from gdd_build import build
from gdd_build.tests.test_build import DATA


def _spin(bet, *steps):
    return {"bet": bet, "round": {"state": [{"type": kind, **more} for kind, more in steps]}}


def test_free_spins_seen_are_counted_in_bets() -> None:
    first = _spin(0.5, ("freeSpinTrigger", {"totalFs": 8}), ("freeSpinRetrigger", {"totalFs": 11}),
                  ("freeSpinEnd", {"amount": 5.0}))
    second = _spin(1, ("freeSpinTrigger", {"totalFs": 12}), ("freeSpinEnd", {"amount": 2.0}))
    rows = dict(build.bonus_seen([first, second]))
    assert rows["Фріспін-бонусів"] == "2"
    assert rows["Спінів на старті"] == "8, 12"
    assert rows["Повторних запусків"] == "1"
    assert rows["Виграш бонусу в ставках"] == "2 – 10"


def test_hold_and_win_counts_both_step_formats_and_its_specials() -> None:
    one = _spin(1, ("holdWinTrigger", {}), ("updateHoldWinSpins", {}), ("collectorHit", {}), ("holdWinEnd", {"amount": 6.5}))
    two = _spin(2, ("holdWinTrigger", {}), ("respin", {}), ("respin", {}), ("finalWin", {"amount": 30}))
    rows = dict(build.bonus_seen([one, two]))
    assert rows["Hold and Win бонусів"] == "2"
    assert rows["Респінів у бонусі"] == "1 – 2"
    assert rows["Виграш Hold and Win в ставках"] == "6.5 – 15"
    assert rows["Особливі механіки в записах"] == "монета-збирач: 1", "no internal step names in a published page"


def test_no_bonus_in_the_recordings_is_said_so() -> None:
    assert build.bonus_seen([_spin(1, ("finalWin", {"amount": 0}))]) == [("Бонусів у записах", "не було")]


def test_acceptance_takes_every_number_from_the_config() -> None:
    rows = dict(build.acceptance(json.loads(json.dumps(DATA["game"]))))
    assert rows["Ставка"] == "приймає 0.10 та 10.00, не приймає 0.00 та 10.10"
    assert rows["Ціна bonus"] == "15 ставок: 7.50 USD при ставці 0.50"
    assert rows["Фріспіни за Scatter"] == "3 → 8"
    assert rows["Повторний запуск"] == "2 → +3"
    assert rows["Стеля виграшу"] == "1000× ставки, більше не платить"
