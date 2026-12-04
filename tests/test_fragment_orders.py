"""Тесты каталога, выдачи через Fragment и fallback на ручную выдачу."""

import json
from unittest.mock import AsyncMock
import httpx
import pytest

from database import Database, OrderRepo, PaymentRepo, SettingsRepo, UserRepo, rub_to_kopeks
from services.fragment import FragmentClient
from services.orders import InsufficientBalanceError, OrderService
from services.payment_processor import PaymentCoordinator
from services.yookassa import YooKassaClient


@pytest.fixture
async def db():
    database = Database(":memory:")
    await database.connect(
        default_settings={
            "star_price_rub": "2.00",
            "min_stars": "50",
            "max_stars": "10000",
            "premium_3m_rub": "1200.00",
            "premium_6m_rub": "1800.00",
            "premium_12m_rub": "3200.00",
        }
    )
    yield database
    await database.close()


async def test_fragment_client_stars_and_premium_success(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        if "searchStarsRecipient" in body:
            calls.append("searchStarsRecipient")
            return httpx.Response(200, json={"found": {"recipient": "rec_1"}})
        if "initBuyStarsRequest" in body:
            calls.append("initBuyStarsRequest")
            return httpx.Response(200, json={"req_id": "req_stars_1"})
        if "getBuyStarsLink" in body:
            calls.append("getBuyStarsLink")
            return httpx.Response(
                200,
                json={
                    "transaction": {
                        "messages": [
                            {"address": "EQ_ADDR", "amount": "150000000", "payload": "dGVzdA=="}
                        ]
                    }
                },
            )
        if "searchPremiumGiftRecipient" in body:
            calls.append("searchPremiumGiftRecipient")
            return httpx.Response(200, json={"found": {"recipient": "rec_prem"}})
        if "initGiftPremiumRequest" in body:
            calls.append("initGiftPremiumRequest")
            return httpx.Response(200, json={"req_id": "req_prem_1"})
        if "getGiftPremiumLink" in body:
            calls.append("getGiftPremiumLink")
            return httpx.Response(
                200,
                json={
                    "transaction": {
                        "messages": [
                            {"address": "EQ_ADDR_P", "amount": "5000000000", "payload": None}
                        ]
                    }
                },
            )
        return httpx.Response(404)

    frag = FragmentClient(
        fragment_hash="h1",
        fragment_cookies="stel_token=x",
        ton_mnemonic="word " * 24,
        transport=httpx.MockTransport(handler),
    )
    monkeypatch.setattr(frag, "_send_ton_transaction", AsyncMock(return_value="ton_tx_999"))

    res_stars = await frag.deliver_stars("@alice", 100)
    assert res_stars.success is True
    assert res_stars.tx_id == "ton_tx_999"

    res_prem = await frag.deliver_premium("@alice", 6)
    assert res_prem.success is True
    assert res_prem.tx_id == "ton_tx_999"
    assert len(calls) == 6


async def test_purchase_with_balance_fallback_to_manual(db: Database) -> None:
    users = UserRepo(db.conn)
    orders = OrderRepo(db.conn)
    payments = PaymentRepo(db.conn)
    settings = SettingsRepo(db.conn)
    await users.upsert_user(10, "alice", "Alice")
    await users.add_balance(10, rub_to_kopeks(300))

    bot = AsyncMock()
    yk = YooKassaClient("shop", "key")
    coord = PaymentCoordinator(yk, payments, orders, bot=bot)
    # Не настроен Fragment -> ожидаем fallback в manual_pending + уведомление админу
    frag = FragmentClient("", "", "")

    svc = OrderService(
        order_repo=orders,
        user_repo=users,
        settings_repo=settings,
        fragment=frag,
        payment_coordinator=coord,
        admin_ids=(999,),
        bot=bot,
    )

    with pytest.raises(InsufficientBalanceError):
        await svc.purchase_with_balance(10, "premium", 3, "@alice")

    order = await svc.purchase_with_balance(10, "stars", 100, "@alice")
    assert order.status == "manual_pending"
    assert order.amount_rub == 200.0

    user = await users.get_user(10)
    assert user is not None and user.balance_rub == 100.0
    # 1 сообщение покупателю + 1 админу
    assert bot.send_message.await_count == 2


async def test_yookassa_order_full_cycle_autodelivery(
    db: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    users = UserRepo(db.conn)
    orders = OrderRepo(db.conn)
    payments = PaymentRepo(db.conn)
    settings = SettingsRepo(db.conn)
    await users.upsert_user(20, "bob", "Bob")

    async def yk_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "id": "yk_ord_1",
                    "status": "pending",
                    "confirmation": {"type": "qr", "confirmation_data": "https://qr.nspk.ru/x"},
                },
            )
        return httpx.Response(200, json={"id": "yk_ord_1", "status": "succeeded"})

    bot = AsyncMock()
    yk = YooKassaClient("shop", "key", transport=httpx.MockTransport(yk_handler))
    coord = PaymentCoordinator(yk, payments, orders, bot=bot)

    frag = FragmentClient("h", "c", "m")
    monkeypatch.setattr(frag, "deliver_premium", AsyncMock(return_value=AsyncMock(success=True, tx_id="tx_prem", error=None)))

    svc = OrderService(
        order_repo=orders,
        user_repo=users,
        settings_repo=settings,
        fragment=frag,
        payment_coordinator=coord,
        admin_ids=(999,),
        bot=bot,
    )
    coord.set_order_paid_callback(svc.fulfill_order)

    order, payment = await svc.create_yookassa_order(20, "premium", 3, "@bob", "sbp")
    assert order.status == "awaiting_payment"
    assert payment.method == "sbp"

    sync_res = await coord.sync_payment(payment.id)
    assert sync_res.newly_succeeded is True

    final_order = await orders.get_order(order.id)
    assert final_order is not None
    assert final_order.status == "completed"
    assert final_order.external_tx_id == "tx_prem"
