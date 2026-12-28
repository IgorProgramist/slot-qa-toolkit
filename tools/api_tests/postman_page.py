"""POSTMAN.html: what each of the six collections checks, how to run it and what the last run showed.

    py -3.14 -I -X utf8 tools/api_tests/postman_page.py                        # build the page
    py -3.14 -I -X utf8 tools/api_tests/postman_page.py --keep <newman folder>  # keep the counts of a run first

A run is `newman run <collection> --delay-request 2000 -r json --reporter-json-export <folder>/<name>.json`.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "tools"))

from common.shell import markdown, shell  # noqa: E402

RUNS = BASE / "tools/testdata/testing" / "postman_runs"
OUT = BASE / "tools/testdata/deployment" / "report" / "reports" / "POSTMAN.html"
# name -> (title, what it checks, why it matters)
ABOUT = {
    "configs": ("Клієнт гри", "Для кожного з 12 слотів віддається index.html клієнта і в ньому названий скрипт гри.",
                "Якщо цього файлу нема, гра не відкриється зовсім."),
    "translations": ("Переклади", "Вісім мовних файлів кожного слота: JSON з усіма ключами англійського файлу, екран подвоєння перекладений, "
                     "мови, якої нема, сервер не віддає.", "Пропущений ключ гравець бачить англійською посеред своєї мови."),
    "assets": ("Скрипти, стилі та картинки", "Скрипти й стилі, які називає клієнт, віддаються. Картинки, яким сервер уже відмовляв, "
               "запитуються знову.", "Червоне тут значить, що файла й досі нема."),
    "response_time": ("Час відповіді", "Сторінка гри, клієнт та англійські тексти кожного слота відповідають швидше ніж за 5 с.",
                      "Це не навантажувальний тест: по одному запиту на файл."),
    "security_headers": ("Захисні заголовки", "HSTS, nosniff, Referrer-Policy, CSP і заборона чужого фрейму на сторінці гри; HSTS і nosniff на клієнті.",
                         "Заголовки кажуть браузеру, як берегти гравця. Червоні перевірки клієнта це порада з безпеки, не помилка гри: "
                         "сайт atata.games віддає HSTS і nosniff, а сервери ігор на cloudfront.net ні. HTTP там переадресовується на HTTPS "
                         "і гравець ці адреси руками не набирає, тому ризик малий. OWASP радить обидва заголовки."),
    "game_pages": ("Сторінки ігор", "Сторінка кожного слота на atata.games відкривається і має заголовок.", "Найпростіша перевірка після релізу."),
}


def summary(report: dict) -> dict:
    """The counts of one newman run and what failed, by the name of the check."""
    run = report["run"]
    failures: dict[str, list[str]] = {}
    for failure in run["failures"]:
        failures.setdefault(failure["error"].get("test") or failure["error"].get("message", ""), []).append(failure["source"]["name"])
    day = datetime.fromtimestamp(run["timings"]["started"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    return {"day": day, "requests": run["stats"]["requests"]["total"], "assertions": run["stats"]["assertions"]["total"],
            "failed": run["stats"]["assertions"]["failed"], "failures": failures}


def _result(path: Path) -> str:
    if not path.is_file():
        return "Останній прогін: не перевірено."
    kept = json.loads(path.read_text(encoding="utf-8"))
    lines = [f"Останній прогін {kept['day']}: запитів {kept['requests']}, перевірок {kept['assertions']}, з них {kept['failed']} не пройшли."]
    lines += [f"- {name}: {len(where)} ({', '.join(where[:4])}{' та інші' if len(where) > 4 else ''})" for name, where in kept["failures"].items()]
    return "\n".join([lines[0], "", *lines[1:]])


def render(runs: Path = RUNS) -> str:
    parts = ["Шість колекцій, усі роблять лише GET публічних статичних файлів: без ставок, без сесії, нічого не змінюють. "
             "Запуск у Postman: Import, далі Run collection з затримкою 2000 мс. Або з командного рядка через Newman, як нижче."]
    for name, (title, what, why) in ABOUT.items():
        parts += [f"## {title}", f"{what} {why}",
                  f"`newman run atata_{name}.postman_collection.json --delay-request 2000` (файл у теці `postman/`)",
                  _result(Path(runs) / f"{name}.json")]
    body = markdown("\n\n".join(parts))
    return shell("Postman: шість колекцій", body, back="../START_HERE.html")


def main(argv: list[str]) -> int:
    if argv == ["--keep"]:
        print("usage: postman_page.py [--keep <folder of newman json reports>]", file=sys.stderr)
        return 2
    if argv[:1] == ["--keep"]:
        RUNS.mkdir(parents=True, exist_ok=True)
        for name in ABOUT:
            report = Path(argv[1]) / f"{name}.json"
            if report.is_file():
                kept = summary(json.loads(report.read_text(encoding="utf-8")))
                (RUNS / f"{name}.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(OUT)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
