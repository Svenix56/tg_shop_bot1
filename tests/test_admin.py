"""Тесты админ-панели: фильтр доступа, ручные заказы, возврат, рассылка."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from config import Settings
from database import Database, OrderRepo, UserRepo, rub_to_kopeks
from handlers.admin import AdminFilter
from services.admin_actions import complete_manual_order, refund_manual_order, run_broadcast


@pytest.fixture
async def db():
    database = Database(":memory:")
    await database.connect()
    yield database
    await database.close()


async def test_admin_filter(tmp_path) -> None:
    settings = Settings(
        bot_token="1:A",
        admin_ids=(777,),
        db_path=tmp_path / "db.sqlite",
        yookassa_shop_id="",
        yookassa_secret_key="",
        yookassa_return_url="https://t.me",
        payment_poll_interval=10,
        payment_ttl_minutes=30,
        fragment_hash="",
        fragment_cookies="",
        ton_mnemonic="",
        ton_api_key="",
        ton_wallet_version="v4r2",
        default_star_price_rub=1.85,
        default_min_stars=50,
        default_max_stars=10000,
        default_premium_3m_rub=1290.0,
        default_premium_6m_rub=1890.0,
        default_premium_12m_rub=3290.0,
    )
    flt = AdminFilter()
    assert await flt(SimpleNamespace(from_user=SimpleNamespace(id=777)), settings) is True
    assert await flt(SimpleNamespace(from_user=SimpleNamespace(id=123)), settings) is False


async def test_manual_order_complete_and_refund(db: Database) -> None:
    users = UserRepo(db.conn)
    orders = OrderRepo(db.conn)
    await users.upsert_user(50, "u50", "User 50")

    o1 = await orders.create_order(
        50, "stars", 100, "@u50", rub_to_kopeks(185), "yookassa_sbp", status="manual_pending"
    )
    o2 = await orders.create_order(
        50, "premium", 3, "@u50", rub_to_kopeks(1290), "balance", status="manual_pending"
    )

    bot = AsyncMock()

    ok1, upd1 = await complete_manual_order(orders, o1.id, bot=bot)
    assert ok1 is True
    assert upd1 is not None and upd1.status == "completed"
    # Повторное завершение невозможно
    ok1_again, _ = await complete_manual_order(orders, o1.id, bot=bot)
    assert ok1_again is False

    ok2, upd2 = await refund_manual_order(orders, users, o2.id, bot=bot)
    assert ok2 is True
    assert upd2 is not None and upd2.status == "refunded"
    user = await users.get_user(50)
    assert user is not None and user.balance_rub == 1290.0


async def test_run_broadcast(db: Database) -> None:
    users = UserRepo(db.conn)
    await users.upsert_user(1, "u1", "U1")
    await users.upsert_user(2, "u2", "U2")

    bot = AsyncMock()

    async def send(uid, text, parse_mode=None):
        if uid == 2:
            raise RuntimeError("bot blocked")

    bot.send_message.side_effect = send
    sent, failed = await run_broadcast(bot, users, "Привет!")
    assert sent == 1
    assert failed == 1
