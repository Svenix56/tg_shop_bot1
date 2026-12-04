"""Тесты управления пакетами каталога, динамического API ЮKassa и .env."""

from pathlib import Path
import httpx
import pytest

from database import (
    Database,
    OrderRepo,
    PackageRepo,
    PaymentRepo,
    SettingsRepo,
    UserRepo,
    rub_to_kopeks,
)
from services.env_sync import update_env_file
from services.fragment import FragmentClient
from services.orders import OrderService
from services.payment_processor import PaymentCoordinator
from services.yookassa import YooKassaClient, YooKassaError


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


async def test_catalog_packages_seeded_and_editable(db: Database) -> None:
    packages = PackageRepo(db.conn)
    stars = await packages.list_packages("stars", only_active=True)
    premium = await packages.list_packages("premium", only_active=True)

    assert [p.quantity for p in stars] == [50, 100, 250, 500, 1000]
    assert [p.quantity for p in premium] == [3, 6, 12]

    # Добавляем новый пакет Stars со скидочной фиксированной ценой
    new_pkg = await packages.upsert_package("stars", "2500 ⭐ (VIP)", 2500, rub_to_kopeks(4200))
    assert new_pkg.price_rub == 4200.0

    # Проверяем OrderService с PackageRepo
    svc = OrderService(
        order_repo=OrderRepo(db.conn),
        user_repo=UserRepo(db.conn),
        settings_repo=SettingsRepo(db.conn),
        fragment=FragmentClient("", "", ""),
        payment_coordinator=PaymentCoordinator(YooKassaClient("", ""), PaymentRepo(db.conn), OrderRepo(db.conn)),
        admin_ids=(1,),
        package_repo=packages,
    )
    assert await svc.calculate_stars_price(2500) == 4200.0
    assert await svc.calculate_stars_price(100) == 200.0  # по курсу 2.00

    # Меняем цену пакета Premium 3 мес.
    prem_3 = await packages.get_by_type_and_qty("premium", 3)
    assert prem_3 is not None
    await packages.update_price(prem_3.id, rub_to_kopeks(999))
    assert await svc.calculate_premium_price(3) == 999.0

    # Отключаем пакет
    await packages.toggle_package(new_pkg.id)
    active_stars = await svc.list_active_stars_packages()
    assert all(p.quantity != 2500 for p, _ in active_stars)


async def test_yookassa_runtime_credentials_and_healthcheck() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/me":
            auth = request.headers.get("Authorization", "")
            # Basic dGVzdF9zaG9wOnRlc3Rfc2VjcmV0 == test_shop:test_secret
            if "dGVzdF9zaG9wOnRlc3Rfc2VjcmV0" in auth:
                return httpx.Response(
                    200,
                    json={"account_id": "test_shop", "status": "enabled", "payment_methods": ["sbp", "bank_card"]},
                )
            return httpx.Response(401, json={"type": "error"})
        return httpx.Response(404)

    client = YooKassaClient("", "", transport=httpx.MockTransport(handler))
    assert client.is_configured is False

    with pytest.raises(YooKassaError):
        await client.check_connection()

    client.update_credentials("test_shop", "wrong_secret")
    with pytest.raises(YooKassaError, match="401"):
        await client.check_connection()

    client.update_credentials("test_shop", "test_secret", "https://t.me/my_shop_bot")
    assert client.is_configured is True
    info = await client.check_connection()
    assert info["account_id"] == "test_shop"
    assert client.default_return_url == "https://t.me/my_shop_bot"


def test_update_env_file_preserves_comments_and_adds_missing(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Main bot\n"
        "BOT_TOKEN=123:XYZ\n"
        "YOOKASSA_SHOP_ID=old\n",
        encoding="utf-8",
    )

    update_env_file(
        env_file,
        {
            "YOOKASSA_SHOP_ID": "new_shop",
            "YOOKASSA_SECRET_KEY": "live_secret",
        },
    )

    content = env_file.read_text(encoding="utf-8")
    assert "# Main bot" in content
    assert "BOT_TOKEN=123:XYZ" in content
    assert "YOOKASSA_SHOP_ID=new_shop" in content
    assert "YOOKASSA_SECRET_KEY=live_secret" in content
