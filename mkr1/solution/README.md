# Аналітичний дайджест клану «Гонджа» (`#G9JUGR9U`)

Легкий Python CLI-інструмент рівня 2 (API / Tools + LLM), який:
1. Отримує актуальні дані клану з Clash Royale API напряму (або через RoyaleAPI proxy / локальний JSON-знімок)
2. Детерміновано рахує усі метрики в Python (`metrics.py`) — місце у війні, відрив/відставання, колоди за сьогодні, MVP, донати, кандидатів на підвищення й попередження, порівняння з попередніми війнами.
3. Передає вже пораховані факти у будь-який **OpenAI-сумісний LLM API** (`llm_client.py`) для формування короткого дайджесту, повідомлень у чат гри (до 256 символів) і чекліста дій лідера.
4. Має валідатор виходу (перевіряє згадані `#TAG`, довжину повідомлень і наявність точної слави) та **автоматичний детермінований fallback-шаблон** на випадок збою API.
5. Автоматично зберігає кожен реальний дайджест і запис журналу в `../evidence/`.

## 1. Встановлення (Python 3.10+)

```bash
cd mkr1/solution
pip install -r requirements.txt
```

## 2. Швидкий тестовий запуск без API-ключів (синтетичні дані)

```bash
python digest.py --demo --offline --show-facts
```

Результат збережеться в `solution/demo_output/` і не потрапить у `evidence/`.

## 3. Налаштування для реальних запусків

Скопіюйте `.env.example` у `.env` і заповніть токени:

```bash
cp .env.example .env      # на Windows PowerShell: Copy-Item .env.example .env
```

- `CR_API_TOKEN` — токен із порталу розробника Clash Royale (за замовчуванням у `.env.example` вказано `[https://proxy.royaleapi.dev/v1](https://proxy.royaleapi.dev/v1)`; для локального запуску з прив'язаною IP-адресою використовується `[https://api.clashroyale.com/v1](https://api.clashroyale.com/v1)`).
- `CR_CLAN_TAG` — `#G9JUGR9U` (клан «Гонджа»).
- `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` — дані будь-якого OpenAI-сумісного провайдера (наприклад, безкоштовний хмарний тариф або локальний Ollama).
- _(Опційно)_ скопіюйте `twinks.json` у `twinks.json`, щоб позначати твінки та ігнорувати службові акаунти.

## 4. Команди запуску

**Живий запуск (CR API + LLM API) зі збереженням сирого JSON-знімка:**
```bash
python digest.py --save-snapshot
```

**Живий запуск без LLM (детермінований шаблон):**
```bash
python digest.py --offline --save-snapshot
```

**Запуск із локального JSON-знімка:**
```bash
python digest.py --input-json path/to/snapshot.json
```

**Зведена статистика всіх реальних запусків для `report.md`:**
```bash
python stats.py
```

## 5. Структура файлів

- `config.py` — налаштування з `.env` і пороги правил.
- `cr_client.py` — клієнт Clash Royale API / RoyaleAPI proxy та завантаження JSON-знімків.
- `metrics.py` — детермінована аналітика клану, війни, архіву та кадрових рекомендацій.
- `llm_client.py` — виклик OpenAI-сумісного LLM API, fallback-шаблон і валідатор відповідей.
- `digest.py` — головна точка входу (CLI + логування в `evidence/`).
- `stats.py` — агрегація `evidence/run_history.jsonl` у таблицю Markdown.
- `sample_data/demo_snapshot.json` — синтетичний тестовий приклад для перевірки без ключів.
