"""Тесты слоя базы данных и атомарности операций."""

import pytest

from database import (
    Database,
    OrderRepo,
    PaymentRepo,
    SettingsRepo,
    SponsorRepo,
    UserRepo,
    rub_to_kopeks,
)


@pytest.fixture
async def db():
    database = Database(":memory:")
    await database.connect(default_settings={"star_price_rub": "1.85"})
    yield database
    await database.close()


async def test_user_balance_atomic_deduction(db: Database) -> None:
    users = UserRepo(db.conn)
    user = await users.upsert_user(1001, "alice", "Alice")
    assert user.balance_rub == 0.0

    await users.add_balance(1001, rub_to_kopeks(100.50))
    updated = await users.get_user(1001)
    assert updated is not None
    assert updated.balance_rub == 100.50

    assert await users.deduct_balance(1001, rub_to_kopeks(150.00)) is False
    assert await users.deduct_balance(1001, rub_to_kopeks(40.25)) is True

    after = await users.get_user(1001)
    assert after is not None
    assert after.balance_rub == 60.25


async def test_sponsor_channels_crud(db: Database) -> None:
    sponsors = SponsorRepo(db.conn)
    ch = await sponsors.add_channel("@my_sponsor", "Мой спонсор", "https://t.me/my_sponsor")
    assert ch.is_active is True

    active = await sponsors.list_channels(only_active=True)
    assert len(active) == 1

    toggled = await sponsors.toggle_channel(ch.id)
    assert toggled is not None and toggled.is_active is False
    assert await sponsors.list_channels(only_active=True) == []
    assert len(await sponsors.list_channels(only_active=False)) == 1

    assert await sponsors.delete_channel(ch.id) is True
    assert await sponsors.list_channels(only_active=False) == []


async def test_payment_idempotent_topup(db: Database) -> None:
    users = UserRepo(db.conn)
    payments = PaymentRepo(db.conn)
    await users.upsert_user(2002, "bob", "Bob")

    payment = await payments.create_payment(
        user_id=2002,
        provider_payment_id="yk_123",
        method="sbp",
        amount_kopeks=rub_to_kopeks(500),
        purpose="topup",
    )

    first = await payments.mark_payment_succeeded_atomic(payment.id)
    second = await payments.mark_payment_succeeded_atomic(payment.id)

    assert first is True
    assert second is False

    user = await users.get_user(2002)
    assert user is not None
    assert user.balance_rub == 500.0


async def test_orders_and_settings(db: Database) -> None:
    users = UserRepo(db.conn)
    orders = OrderRepo(db.conn)
    settings = SettingsRepo(db.conn)

    assert await settings.get_float("star_price_rub") == 1.85
    await settings.set("star_price_rub", "2.10")
    assert await settings.get_float("star_price_rub") == 2.10

    await users.upsert_user(3003, "carl", "Carl")
    order = await orders.create_order(
        user_id=3003,
        product_type="stars",
        quantity=100,
        target_username="@carl",
        amount_kopeks=rub_to_kopeks(210),
        payment_source="balance",
        status="completed",
    )
    assert order.amount_rub == 210.0

    stats = await orders.get_stats()
    assert stats["total_orders"] == 1
    assert stats["completed_orders"] == 1
    assert stats["revenue_rub"] == 210.0
