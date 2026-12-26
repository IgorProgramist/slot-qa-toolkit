# slot-qa-toolkit

QA-інструменти для слотів з тестами: запис раундів, перевірки виграшів та балансу, правила проти гри, локалізація.
Проєкт тестового завдання; документи здачі тут не лежать. Запуски тільки на демо з віртуальними грошима.

## Запуск (Windows, Python 3.14, Node 21 або новіший, перевірено на 24)

    py -3.14 -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    npm install
    npx playwright install chromium firefox webkit msedge
    python -I -m pytest TOOLS -q -p no:cacheprovider

Усі три набори тестів (pytest, node, Playwright) однією командою: `python -I TOOLS/run_tests.py`. Тести спільних скриптів:
`python -I -m pytest shared -q -p no:cacheprovider`. Newman не обов'язковий: без нього його тест пропускається.

Числа тестів у документах рахують повний робочий репозиторій. У пакеті тестів менше, бо тести самої здачі та моїх
внутрішніх скриптів сюди не входять.

На Linux та macOS замість перших двох рядків `python3.14 -m venv .venv` та `. .venv/bin/activate`.

Тести, які перевіряють саму подачу (потребують знімків, чернеток чи git-історії), у пакет не входять.

## Живий прогін

Щоб побачити результати, запускати нічого не треба: досить `documents/`. Живий прогін (потрібна мережа):

    python -I TOOLS/run_live.py slot_milk --spins 3

Він відкриває демо на atata.games, робить 3 спіни на віртуальні гроші та пише `report.html` у папку
`06_DEPLOYMENT/TECHNICAL_ASSIMENT/evidence/slot_milk/<дата>_live/`. Без вікна (сервер, Linux) додайте `--viewport 1920x1080`.

Окремих файлів знімків та відео в пакеті нема (знімки багів вбудовані у звіти), відео багів на картках Trello.
Локальні шляхи в текстах замінені на `<repo>` та `<home>`.
