# 📱 Avito iPhone Monitor Bot

Telegram-бот, который следит за выдачей Avito и присылает **только выгодные**
объявления iPhone: ниже лимита поиска, ниже личной таблицы цен по моделям или
ниже медианы рынка на заданный процент. Весь интерфейс — inline-кнопки и
FSM-сценарии внутри чата с ботом.

```
app/
├── config.py                 # pydantic-settings: .env → типизированный Settings
├── models.py                 # Pydantic + dataclass модели/DTO
├── doctor.py                 # офлайн-самодиагностика (python -m app.doctor)
├── main.py                   # точка входа, graceful shutdown
├── storage/db.py             # aiosqlite: WAL, индексы, миграции
├── services/
│   ├── avito_client.py       # curl_cffi (chrome124), прокси, JSON→HTML парсинг
│   ├── deal_analyzer.py      # модели iPhone, стоп-слова, медианы, скоринг
│   ├── notifier.py           # отправка в Telegram (html.escape, retry, photo→text)
│   └── worker.py             # планировщик: Semaphore, очередь уведомлений
├── bot/
│   ├── keyboards.py          # inline-клавиатуры (callback_data ≤ 64 байт)
│   ├── states.py             # FSM-состояния
│   ├── filters.py            # ADMIN_IDS
│   ├── middlewares.py        # доступ + перехват ошибок
│   ├── ui.py                 # безопасный edit_text / тексты экранов
│   ├── context.py            # DI-контейнер BotContext
│   └── handlers/             # searches / prices / stopwords / settings / common
└── utils/                    # logging (ротация) + retry (backoff, jitter)
```

## Быстрый старт (в один клик)

```bash
./start.sh            # Linux / macOS
start.bat             # Windows (двойной клик)
```

Скрипт сам создаст `.venv`, поставит зависимости, создаст `.env`,
проверит конфигурацию (`app.doctor`) и запустит бота.
Флаги: `--check` (только диагностика), `--reinstall` (переустановить зависимости).

**Пошаговая инструкция для новичка — [INSTALL.md](INSTALL.md)**
(бот у @BotFather, свой Telegram ID, Windows/macOS/Linux/VPS/Docker, привязка
группы, разбор типичных ошибок).

### Вручную

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # вписать BOT_TOKEN и ADMIN_IDS
python -m app.doctor          # офлайн-проверка конфига, БД, парсера
python -m app.main
```

### В Docker

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f --tail=200
```

## Строка для `.env`

```
BOT_TOKEN=123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
ADMIN_IDS=123456789
DEFAULT_CHECK_INTERVAL=180
DB_PATH=data/bot.db
PROXY_LIST=
```

`ADMIN_IDS` — через запятую (пусто = доступ у всех). `PROXY_LIST` — через
запятую или построчно, формат `scheme://[user:pass@]host:port`
(`http`, `https`, `socks4`, `socks5`).

## Что умеет

* **Поиски**: ссылка Avito (`www.`/`m.`) нормализуется к `https://www.avito.ru/…`
  с принудительным `s=104` (свежие первыми).
* **Фильтры**: макс. цена, % от рынка (медиана текущей выдачи), мин. рейтинг
  продавца, «только частные лица», стоп-слова (редактируются в чате).
* **Цены по моделям**: `13 128 38000` → правило «iPhone 13 до 38 000 ₽»
  (память вводится для точности, правило действует на модель).
* **Первый прогон** сохраняет выдачу в `seen_items` и присылает 1–3 лучших без
  спама, дальше — только новые объявления и падения цены ≥ 5 %.
* **Уведомления**: фото + HTML-карточка, кнопка «Открыть на Avito» и
  «🔕 В ЧС» (скрыть модель/продавца).
* **Прокси-пул**, cooldown после 403/429, повтор через другой прокси.
* **Привязка группы/канала** к каждому поиску (chat_id или пересылка сообщения).

## Проверки

```bash
python -m pytest -q      # 142 теста
python -m mypy app       # строгая типизация
python -m ruff check app tests
```

## Ограничения

Avito активно борется с парсингом. Встроенных обходов капчи нет: при 403/429
бот пишет в лог, ставит поиск на паузу (backoff) и уведомляет в «📊 Статус».
Для стабильной работы используйте резидентные прокси и интервал ≥ 3 минут.
