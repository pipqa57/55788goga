"""Общие фикстуры: временная БД, тестовые настройки, объекты моделей."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.models import AvitoItem, SearchTask, SellerType  # noqa: E402
from app.storage.db import Database  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        bot_token="123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        admin_ids=[],
        db_path=tmp_path / "test.db",
        log_file=str(tmp_path / "test.log"),
        log_level="INFO",
        proxy_list=[],
        default_check_interval=180,
    )


@pytest_asyncio.fixture()
async def db(settings: Settings) -> AsyncIterator[Database]:
    database = Database(settings.db_path)
    await database.connect()
    try:
        yield database
    finally:
        await database.close()


@pytest.fixture()
def search_task() -> SearchTask:
    return SearchTask(
        user_id=42,
        title="Москва iPhone 13-15",
        url="https://www.avito.ru/moskva/telefony/mobilnye_telefony/apple-ASgBAgICAkS0A9zFkQ0",
        max_price=40000,
        discount_pct=10.0,
        only_private=False,
    )


@pytest.fixture()
def make_item() -> callable:
    def factory(
        item_id: str = "123456789",
        title: str = "iPhone 13 128GB",
        price: int | None = 38000,
        description: str = "Отличное состояние, без ремонта",
        rating: float | None = 4.9,
        reviews: int | None = 120,
        seller_type: SellerType = SellerType.PRIVATE,
        seller_id: str | None = "seller-1",
        url: str | None = None,
    ) -> AvitoItem:
        return AvitoItem(
            item_id=item_id,
            title=title,
            price=price,
            description=description,
            seller_rating=rating,
            reviews_count=reviews,
            seller_type=seller_type,
            seller_id=seller_id,
            url=url or f"https://www.avito.ru/{item_id}",
        )

    return factory
