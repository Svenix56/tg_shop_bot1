"""Тесты интеграции ЮKassa (СБП и Карта) и координатора платежей."""

import json
from unittest.mock import AsyncMock
import httpx
import pytest

from database import Database, OrderRepo, PaymentRepo, UserRepo
from services.payment_processor import PaymentCoordinator
from services.yookassa import YooKassaClient, make_qr_png


@pytest.fixture
async def db():
    database = Database(":memory:")
    await database.connect()
    yield database
    await database.close()


async def test_yookassa_client_sbp_and_card_payloads() -> None:
    captured_requests: list[tuple[str, str, dict]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        captured_requests.append((request.method, request.url.path, body))

        if request.method == "POST" and request.url.path == "/v3/payments":
            method_type = body["payment_method_data"]["type"]
            if method_type == "sbp":
                return httpx.Response(
                    200,
                    json={
                        "id": "yk_sbp_1",
                        "status": "pending",
                        "confirmation": {
                            "type": "qr",
                            "confirmation_data": "https://qr.nspk.ru/AD10000",
                        },
                    },
                )
            return httpx.Response(
                200,
                json={
                    "id": "yk_card_1",
                    "status": "pending",
                    "confirmation": {
                        "type": "redirect",
                        "confirmation_url": "https://yoomoney.ru/checkout/1",
                    },
                },
            )

        if request.method == "GET" and request.url.path == "/v3/payments/yk_sbp_1":
            return httpx.Response(200, json={"id": "yk_sbp_1", "status": "succeeded"})

        return httpx.Response(404)

    client = YooKassaClient(
        shop_id="12345",
        secret_key="secret",
        default_return_url="https://t.me/my_bot",
        transport=httpx.MockTransport(handler),
    )

    sbp_res = await client.create_payment(250.0, "sbp", "Тест СБП")
    assert sbp_res.provider_payment_id == "yk_sbp_1"
    assert sbp_res.sbp_qr_data == "https://qr.nspk.ru/AD10000"
    assert len(make_qr_png(sbp_res.sbp_qr_data)) > 100

    card_res = await client.create_payment(500.5, "bank_card", "Тест Карта")
    assert card_res.provider_payment_id == "yk_card_1"
    assert card_res.confirmation_url == "https://yoomoney.ru/checkout/1"

    assert captured_requests[0][2]["payment_method_data"]["type"] == "sbp"
    assert captured_requests[0][2]["confirmation"]["type"] == "qr"
    assert captured_requests[1][2]["payment_method_data"]["type"] == "bank_card"
    assert captured_requests[1][2]["confirmation"]["return_url"] == "https://t.me/my_bot"

    status = await client.get_payment_status("yk_sbp_1")
    assert status == "succeeded"


async def test_payment_coordinator_idempotent_topup_and_order_callback(db: Database) -> None:
    users = UserRepo(db.conn)
    payments = PaymentRepo(db.conn)
    orders = OrderRepo(db.conn)
    await users.upsert_user(42, "u42", "User 42")

    statuses = {"yk_topup": "succeeded", "yk_order": "succeeded"}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            pid = "yk_topup" if "Пополнение" in json.loads(request.content)["description"] else "yk_order"
            return httpx.Response(
                200,
                json={
                    "id": pid,
                    "status": "pending",
                    "confirmation": {"type": "qr", "confirmation_data": "https://qr.nspk.ru/test"},
                },
            )
        pid = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"id": pid, "status": statuses[pid]})

    yk = YooKassaClient("shop", "key", transport=httpx.MockTransport(handler))
    bot = AsyncMock()
    paid_orders: list[int] = []

    async def on_paid(order_id: int) -> None:
        paid_orders.append(order_id)

    coord = PaymentCoordinator(yk, payments, orders, bot=bot, on_order_paid=on_paid)

    # Пополнение
    p_topup = await coord.create_topup_payment(42, 300.0, "sbp")
    r1 = await coord.sync_payment(p_topup.id)
    r2 = await coord.sync_payment(p_topup.id)
    assert r1.newly_succeeded is True
    assert r2.newly_succeeded is False
    user = await users.get_user(42)
    assert user is not None and user.balance_rub == 300.0
    bot.send_message.assert_awaited_once()

    # Заказ
    order = await orders.create_order(42, "stars", 100, "@u42", 18500, "yookassa")
    p_order = await coord.create_order_payment(42, order.id, 185.0, "bank_card", "100 Stars")
    ro1 = await coord.sync_payment(p_order.id)
    ro2 = await coord.sync_payment(p_order.id)
    assert ro1.newly_succeeded is True
    assert ro2.newly_succeeded is False
    assert paid_orders == [order.id]
