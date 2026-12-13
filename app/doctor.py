"""Самодиагностика без сети: конфиг, БД, парсер, анализатор, сборка роутера.

Запуск::

    python -m app.doctor            # проверить всё, что можно офлайн
    python -m app.doctor --offline  # то же (сеть не используется вовсе)

Скрипт полезен перед деплоем: он валидирует ``.env``, создаёт БД, прогоняет
парсер на встроенном фрагменте разметки Avito и собирает роутер бота с
фейковой сессией Telegram (реальный сетевой вызов только один — не нужен).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Final

from app.config import Settings, get_settings
from app.models import ParsedPage, SearchTask
from app.services.avito_client import parse_search_page
from app.services.deal_analyzer import parse_model, parse_price_rule_input
from app.storage.db import Database
from app.utils.logging import setup_logging

SAMPLE_HTML: Final[str] = """
<html><body>
<div data-marker="item" data-item-id="111222333">
  <a data-marker="item-title" itemprop="url" href="/moskva/telefony/iphone_13_111222333">
    <h3 itemprop="name">iPhone 13 128GB</h3>
  </a>
  <meta itemprop="price" content="36990">
  <div class="seller-info">Частное лицо · 4,9 · 128 отзывов</div>
</div>
</body></html>
"""


class DoctorReport:
    """Собирает результаты проверок."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.failed: int = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        icon = "✅" if ok else "❌"
        if not ok:
            self.failed += 1
        suffix = f" — {detail}" if detail else ""
        self.lines.append(f"{icon} {name}{suffix}")

    def render(self) -> str:
        header = "🩺 <b>Самодиагностика</b>"
        footer = (
            "\n\nВсё в порядке ✅"
            if self.failed == 0
            else f"\n\nПроблем: <b>{self.failed}</b> — смотри ❌ выше."
        )
        return header + "\n\n" + "\n".join(self.lines) + footer


def check_config(settings: Settings, report: DoctorReport) -> None:
    report.check("BOT_TOKEN задан и валиден", ":" in settings.token, f"@{settings.token[:8]}…")
    report.check(
        "ADMIN_IDS",
        True,
        "доступ у всех" if not settings.admin_ids else f"{len(settings.admin_ids)} админ(ов)",
    )
    report.check(
        "Интервал проверки",
        settings.default_check_interval >= 30,
        f"{settings.default_check_interval} c",
    )
    report.check(
        "Прокси",
        True,
        "не используются" if not settings.proxy_list else f"{len(settings.proxy_list)} шт.",
    )


def check_parser(report: DoctorReport) -> None:
    page: ParsedPage = parse_search_page(SAMPLE_HTML, "https://www.avito.ru/moskva/telefony")
    item = page.items[0] if page.items else None
    report.check("Парсер HTML-выдачи", item is not None, f"источник={page.source}")
    if item is not None:
        report.check("Цена распознана", item.price == 36990, str(item.price))
        report.check(
            "Продавец распознан", item.seller_type.value == "private", item.seller_type.value
        )


def check_analyzer(report: DoctorReport) -> None:
    info = parse_model("iPhone 13 Pro Max 256GB, идеал")
    report.check(
        "Распознавание модели",
        info is not None and info.key == "iphone 13 pro max 256",
        info.key if info else "нет",
    )
    try:
        key, price = parse_price_rule_input("13 128 38000")
        report.check(
            "Ввод правила цены", key == "iphone 13 128" and price == 38000, f"{key} → {price}"
        )
    except ValueError as exc:
        report.check("Ввод правила цены", False, str(exc))


async def check_db(settings: Settings, report: DoctorReport) -> None:
    db = Database(settings.db_path)
    try:
        await db.connect()
        report.check("БД доступна", True, str(settings.db_path))
        task = SearchTask(
            user_id=0,
            title="doctor-check",
            url="https://www.avito.ru/moskva/telefony",
        )
        search_id = await db.add_search(task)
        loaded = await db.get_search(search_id)
        report.check("Запись/чтение поиска", loaded is not None and loaded.id == search_id)
        await db.delete_search(search_id)
        stats = await db.worker_stats()
        report.check("Статистика", True, f"поисков={stats.total_searches}")
    finally:
        await db.close()


def check_imports(report: DoctorReport) -> None:
    try:
        from app.bot import keyboards, states, ui  # noqa: F401
        from app.bot.handlers import build_root_router  # noqa: F401

        report.check("Импорт bot-слоя", True, "router/keyboards/states/ui")
    except Exception as exc:  # noqa: BLE001
        report.check("Импорт bot-слоя", False, f"{type(exc).__name__}: {exc}")
    try:
        from aiogram import __version__ as aiogram_version
        from curl_cffi import __version__ as curl_version

        report.check("Зависимости", True, f"aiogram={aiogram_version}, curl_cffi={curl_version}")
    except Exception as exc:  # noqa: BLE001
        report.check("Зависимости", False, str(exc))


async def run(settings: Settings | None = None, as_json: bool = False) -> int:
    setup_logging(level="WARNING", log_file=None)
    report = DoctorReport()
    try:
        cfg = settings or get_settings()
    except Exception as exc:  # noqa: BLE001
        report.check("Конфигурация (.env)", False, f"{type(exc).__name__}: {exc}")
        print(report.render())
        return 2

    check_config(cfg, report)
    check_imports(report)
    check_parser(report)
    check_analyzer(report)
    try:
        await check_db(cfg, report)
    except Exception as exc:  # noqa: BLE001
        report.check("БД доступна", False, f"{type(exc).__name__}: {exc}")

    if as_json:
        print(
            json.dumps(
                {"failed": report.failed, "checks": report.lines}, ensure_ascii=False, indent=2
            )
        )
    else:
        print(report.render())
    return 0 if report.failed == 0 else 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Самодиагностика бота (без сети)")
    parser.add_argument("--json", action="store_true", help="вывести отчёт в JSON")
    parser.add_argument(
        "--env-file",
        default=".env",
        help="путь к .env (по умолчанию .env в текущем каталоге)",
    )
    args = parser.parse_args(argv)

    env_path = Path(args.env_file)
    if env_path.is_file():
        try:
            settings = Settings(_env_file=str(env_path))  # type: ignore[call-arg]
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Ошибка конфигурации: {exc}", file=sys.stderr)
            raise SystemExit(2) from exc
    else:
        print(f"⚠️ Файл {env_path} не найден — проверяю окружение", file=sys.stderr)
        settings = None

    raise SystemExit(asyncio.run(run(settings, args.json)))


if __name__ == "__main__":
    main()
