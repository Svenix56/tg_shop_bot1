"""Точка входа Telegram-бота tg_shop_bot."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import load_settings
from database import (
    Database,
    OrderRepo,
    PackageRepo,
    PaymentRepo,
    SettingsRepo,
    SponsorRepo,
    UserRepo,
)
from handlers import admin, catalog, payments, profile, start
from middlewares.sponsor_check import SponsorCheckMiddleware
from services.fragment import FragmentClient
from services.orders import OrderService
from services.payment_processor import PaymentCoordinator
from services.sponsor import SponsorService
from services.yookassa import YooKassaClient

logger = logging.getLogger(__name__)


async def _payment_polling_loop(
    coordinator: PaymentCoordinator,
    interval_seconds: int,
    ttl_minutes: int,
) -> None:
    while True:
        try:
            if coordinator.is_ready:
                await coordinator.poll_pending_payments(ttl_minutes=ttl_minutes)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Неожиданная ошибка в цикле опроса платежей ЮKassa")
        await asyncio.sleep(interval_seconds)


async def main() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    db = Database(settings.db_path)
    await db.connect(default_settings=settings.default_prices)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    user_repo = UserRepo(db.conn)
    sponsor_repo = SponsorRepo(db.conn)
    settings_repo = SettingsRepo(db.conn)
    order_repo = OrderRepo(db.conn)
    payment_repo = PaymentRepo(db.conn)
    package_repo = PackageRepo(db.conn)

    # Приоритет реквизитов ЮKassa из БД (если заданы через админ-панель), иначе из .env
    yk_shop_id = await settings_repo.get("yookassa_shop_id") or settings.yookassa_shop_id
    yk_secret_key = await settings_repo.get("yookassa_secret_key") or settings.yookassa_secret_key
    yk_return_url = await settings_repo.get("yookassa_return_url") or settings.yookassa_return_url

    sponsor_service = SponsorService(bot, sponsor_repo)
    yookassa_client = YooKassaClient(
        shop_id=yk_shop_id,
        secret_key=yk_secret_key,
        default_return_url=yk_return_url,
    )
    payment_coordinator = PaymentCoordinator(
        yookassa=yookassa_client,
        payment_repo=payment_repo,
        order_repo=order_repo,
        bot=bot,
    )
    fragment_hash = await settings_repo.get("fragment_hash") or settings.fragment_hash
    fragment_cookies = await settings_repo.get("fragment_cookies") or settings.fragment_cookies
    ton_mnemonic = await settings_repo.get("ton_mnemonic") or settings.ton_mnemonic
    ton_api_key = await settings_repo.get("ton_api_key") or settings.ton_api_key
    ton_wallet_version = await settings_repo.get("ton_wallet_version") or settings.ton_wallet_version

    fragment_client = FragmentClient(
        fragment_hash=fragment_hash,
        fragment_cookies=fragment_cookies,
        ton_mnemonic=ton_mnemonic,
        ton_api_key=ton_api_key,
        wallet_version=ton_wallet_version,
    )
    order_service = OrderService(
        order_repo=order_repo,
        user_repo=user_repo,
        settings_repo=settings_repo,
        fragment=fragment_client,
        payment_coordinator=payment_coordinator,
        admin_ids=settings.admin_ids,
        bot=bot,
        package_repo=package_repo,
    )
    payment_coordinator.set_order_paid_callback(order_service.fulfill_order)

    sponsor_mw = SponsorCheckMiddleware(
        user_repo=user_repo,
        sponsor_service=sponsor_service,
        admin_ids=settings.admin_ids,
    )
    dp.message.outer_middleware(sponsor_mw)
    dp.callback_query.outer_middleware(sponsor_mw)

    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(catalog.router)
    dp.include_router(payments.router)
    dp.include_router(profile.router)

    workflow_data = {
        "settings": settings,
        "env_path": Path(".env"),
        "user_repo": user_repo,
        "sponsor_repo": sponsor_repo,
        "settings_repo": settings_repo,
        "order_repo": order_repo,
        "payment_repo": payment_repo,
        "package_repo": package_repo,
        "sponsor_service": sponsor_service,
        "yookassa_client": yookassa_client,
        "fragment_client": fragment_client,
        "payment_coordinator": payment_coordinator,
        "order_service": order_service,
    }

    if not yookassa_client.is_configured:
        logger.warning("ЮKassa не настроена — задайте ключи в .env или через /admin -> API ЮKassa.")

    poll_task = asyncio.create_task(
        _payment_polling_loop(
            payment_coordinator,
            interval_seconds=settings.payment_poll_interval,
            ttl_minutes=settings.payment_ttl_minutes,
        )
    )

    try:
        logger.info("Запуск tg_shop_bot...")
        await dp.start_polling(bot, **workflow_data)
    finally:
        poll_task.cancel()
        try:
            await poll_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
