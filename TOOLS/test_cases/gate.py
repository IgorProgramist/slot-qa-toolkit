"""A prototype release gate over the recorded verdicts: one line per slot, and the slots that share a math build.

The demo is not a stage: the card shows how the gate would read, not a release decision.
"""

from html import escape


def verdict(slot: str, bugs: list[dict], statuses: list[str]) -> tuple[str, list[str]]:
    """NO-GO on a High bug of the slot; "not full" while a case is not run or failed, or none passed; else GO."""
    high = [bug["id"] for bug in bugs if slot in bug.get("slots", []) and bug["severity"].startswith("High")]
    if high:
        return "NO-GO", high
    failed, waiting = statuses.count("fail"), statuses.count("not_run")
    if failed or waiting or "pass" not in statuses:
        return "НЕ ПОВНО", [f"кейсів не пройшло: {failed}, не проходились: {waiting}"]
    return "GO", []


def build_groups(items: list[dict], bugs: list[dict]) -> list[dict]:
    """Builds that more than one slot runs on, with the bugs seen on each of those slots."""
    builds: dict[str, list[dict]] = {}
    for item in items:
        if item.get("build"):
            builds.setdefault(item["build"], []).append(item)
    groups = []
    for build, shared in builds.items():
        if len(shared) < 2:
            continue
        found = {bug["id"]: [item["title"] for item in shared if item["slot"] in bug.get("slots", [])] for bug in bugs}
        groups.append({"build": build, "slots": [item["title"] for item in shared],
                       "bugs": {name: titles for name, titles in found.items() if titles}})
    return groups


def render(items: list[dict], bugs: list[dict]) -> str:
    every = [bug for bug in bugs if bug["severity"].startswith("High") and {item["slot"] for item in items} <= set(bug.get("slots", []))]
    common = f"<p><b>{escape(', '.join(bug['id'] for bug in every))} блокує всі слоти</b>, тож ворота зараз закриті для кожного. Нижче стан кожного без цього спільного блокера.</p>" if every else ""
    rows = ""
    for item in items:
        word, why = verdict(item["slot"], [bug for bug in bugs if bug not in every], [result.status for _, result in item.get("cases", [])])
        rows += f"<tr><td>{escape(item['title'])}</td><td><b>{word}</b></td><td>{escape(', '.join(why))}</td></tr>"
    shared = ""
    for group in build_groups(items, bugs):
        seen = "; ".join(f"{name}: {', '.join(titles)}" for name, titles in group["bugs"].items()) or "багів не знайдено"
        shared += (f"<tr><td>{escape(group['build'])}</td><td>{escape(', '.join(group['slots']))}</td>"
                   f"<td>{escape(seen)}</td></tr>")
    return (
        f"<h2>Прототип воріт релізу</h2><p>Так ворота читали б записані вердикти: NO-GO, якщо на слоті є баг High; "
        f"НЕ ПОВНО, поки кейс не пройшов або не проходився. Це демо, рішення про реліз тут не приймається.</p>{common}"
        f"<table><tr><th>Слот</th><th>Ворота</th><th>Чому</th></tr>{rows}</table>"
        "<h2>Спільні білди математики</h2><p>Баг одного слота варто перепровірити на сусідах по білду. "
        "Це кандидати на перевірку, а не доведені баги.</p>"
        f"<table><tr><th>Білд</th><th>Слоти</th><th>Де бачили баги</th></tr>{shared}</table>"
    )
