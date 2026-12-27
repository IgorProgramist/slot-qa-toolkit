# slot-qa-toolkit

QA-інструменти для слотів з тестами: запис раундів, перевірки виграшів та балансу, правила проти гри, локалізація.
Проєкт тестового завдання; документи здачі тут не лежать. Запуски тільки на демо з віртуальними грошима.

## Запуск (Windows, Python 3.14, Node 21 або новіший, перевірено на 24)

    py -3.14 -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    npm install
    npx playwright install chromium firefox webkit msedge
    python -I -m pytest tools -q -p no:cacheprovider

Усі три набори тестів (pytest, node, Playwright) однією командою: `python -I tools/run_tests.py`. Newman не
обов'язковий: без нього його тест пропускається. Службові скрипти здачі (пакування, коміт, звірки документів) сюди не входять.

Числа тестів у документах рахують повний робочий репозиторій: у пакеті тестів менше.

## Живий прогін

Щоб побачити результати, запускати нічого не треба: досить `documents/`. Живий прогін (потрібна мережа):

    python -I tools/run_live.py slot_milk --spins 3

Він відкриває демо на atata.games, робить 3 спіни на віртуальні гроші та пише `report.html` у папку
`testdata/deployment/report/evidence/slot_milk/<дата>_live/`. Без вікна (сервер, Linux) додайте `--viewport 1920x1080`.

Окремих файлів відео в пакеті нема: відео багів на картках Trello. Локальні шляхи в текстах замінені на `<repo>` та `<home>`.
