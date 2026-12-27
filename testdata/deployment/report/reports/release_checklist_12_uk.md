# Релізний чекліст: усі 12 слотів, пункти, які судить інструмент

У рядках про раунди `pass` стоїть тільки там, де записаний раунд зійшовся за кожним правилом рядка.
У рядках REL-10 `pass` означає: екран слота виміряний на всіх формах і баг цього пункту на ньому не заведений.
«—» означає, що перевірити нема з чим.
Повний чекліст із ручними пунктами для трьох слотів: `release_checklist_uk.md`.

| Перевірка | christmas_coin | glifo | glifo_lighthouse | halloween_coin | joker_256_ways | joker_777 | joker_coin | joker_coin2 | milk | minotaur_temple | santas_jugs | sekhmets_jugs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| REL-1.1 Заявлені виграші платять за пейтейблом | pass | fail (BUG-02) | fail (BUG-02) | pass | pass | — (у конфігу нема пейтейблу) | pass | pass | pass | pass | pass | pass |
| REL-1.3 Ставка в межах та кратна кроку | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass |
| REL-1.3b Списано ставку × ціну режиму | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass |
| REL-1.4 Баланс: списання та зарахування без дублів | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass |
| REL-9.1 Хеш серверного сіду той самий, nonce росте | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass |
| CS-1 Кожна подія раунду має відповідь | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass | pass |
| REL-10.2 Телефон боком: гру видно та можна запустити | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19, BUG-22) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) | fail (BUG-07, BUG-19) |
| REL-10.1 Кнопки не накривають одна одну на всіх формах екрана | fail (BUG-19) | fail (BUG-19) | fail (BUG-19) | fail (BUG-19) | fail (BUG-19, BUG-20) | fail (BUG-19) | fail (BUG-18, BUG-19, BUG-20) | fail (BUG-18, BUG-19, BUG-20) | fail (BUG-19, BUG-20) | fail (BUG-19) | fail (BUG-19) | fail (BUG-19) |

Записів не прочитано: 2.

- slot_christmas_coin/2026-12-22_rules: не прочитано, запис порожній або обірваний, за ним нічого не судили
- slot_santas_jugs/2026-12-22_webkit3: не прочитано, запис порожній або обірваний, за ним нічого не судили
