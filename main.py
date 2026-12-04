"""Точка входа Telegram-бота tg_shop_bot."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import load_settings
from database import (
    Database,
    OrderRepo,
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

    sponsor_service = SponsorService(bot, sponsor_repo)
    yookassa_client = YooKassaClient(
        shop_id=settings.yookassa_shop_id,
        secret_key=settings.yookassa_secret_key,
        default_return_url=settings.yookassa_return_url,
    )
    payment_coordinator = PaymentCoordinator(
        yookassa=yookassa_client,
        payment_repo=payment_repo,
        order_repo=order_repo,
        bot=bot,
    )
    fragment_client = FragmentClient(
        fragment_hash=settings.fragment_hash,
        fragment_cookies=settings.fragment_cookies,
        ton_mnemonic=settings.ton_mnemonic,
        ton_api_key=settings.ton_api_key,
        wallet_version=settings.ton_wallet_version,
    )
    order_service = OrderService(
        order_repo=order_repo,
        user_repo=user_repo,
        settings_repo=settings_repo,
        fragment=fragment_client,
        payment_coordinator=payment_coordinator,
        admin_ids=settings.admin_ids,
        bot=bot,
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
        "user_repo": user_repo,
        "sponsor_repo": sponsor_repo,
        "settings_repo": settings_repo,
        "order_repo": order_repo,
        "payment_repo": payment_repo,
        "sponsor_service": sponsor_service,
        "payment_coordinator": payment_coordinator,
        "order_service": order_service,
    }

    poll_task: asyncio.Task[None] | None = None
    if settings.yookassa_configured:
        poll_task = asyncio.create_task(
            _payment_polling_loop(
                payment_coordinator,
                interval_seconds=settings.payment_poll_interval,
                ttl_minutes=settings.payment_ttl_minutes,
            )
        )
    else:
        logger.warning("ЮKassa не настроена (YOOKASSA_SHOP_ID / YOOKASSA_SECRET_KEY пусты).")

    try:
        logger.info("Запуск tg_shop_bot...")
        await dp.start_polling(bot, **workflow_data)
    finally:
        if poll_task is not None:
            poll_task.cancel()
            try:
                await poll_task
            except asyncio.CancelledError:
                pass
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
