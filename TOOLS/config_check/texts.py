"""The rules texts of a slot (`/translations/lang_en.json`) and the numbers the game fills into them.

The texts are templates: `{fs3}`, `{cap}` and the like are filled from the config by the client. Comparing a rendered
text with the config therefore catches a placeholder used in the wrong sentence and numbers typed by hand, not a
wrong value inside the config itself.
"""

import re
from decimal import Decimal

from common.config import GameConfig
from config_check.facts import config_facts

RULE_PREFIXES = ("PT_", "pt.", "rules.", "intro.", "fs.", "hw.", "dc.")
PLACEHOLDERS = {
    "cap": "max_multiplier", "WIN_CAP": "max_multiplier", "lines": "lines", "LINES": "lines", "ways": "ways",
    "fs3": "free_spins.3", "fs4": "free_spins.4", "r2": "retrigger.2", "r3": "retrigger.3", "r4": "retrigger.4",
    "PRICE_S1": "buy.buy_S1", "PRICE_S2": "buy.buy_S2", "PRICE_S3": "buy.buy_S3", "PRICE_ALL": "buy.buy_S123",
    "fsPrice": "buy.bonus", "hwPrice": "buy.holdwin",
}


def rules_text(lang: dict) -> str:
    return "\n".join(f"{key}: {value}" for key, value in lang.items() if key.startswith(RULE_PREFIXES))


def render(text: str, config: GameConfig) -> str:
    """Fill the placeholders whose meaning is known; an unknown one stays as written."""
    values: dict[str, object] = dict(config_facts(config))
    values |= {"cols": config.grid_reels, "rows": config.grid_rows[0] if config.grid_rows else None}

    def fill(match: re.Match) -> str:
        name = match[1]
        value = values.get(PLACEHOLDERS.get(name, name))
        if value is None:
            return match[0]
        return f"{value.normalize():f}" if isinstance(value, Decimal) else str(value)

    return re.sub(r"\{([A-Za-z0-9_]+)\}", fill, text)
