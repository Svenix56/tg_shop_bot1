"""Middleware проверки обязательной подписки на ТГК спонсоров."""

from __future__ import annotations

from typing import Any, Awaitable, Callable
from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from database.repositories import UserRepo
from keyboards.user_kb import build_sponsor_keyboard
from services.sponsor import SponsorService


SUBSCRIPTION_TEXT = (
    "🔒 <b>Доступ к магазину ограничен</b>\n\n"
    "<blockquote>Для продолжения работы с ботом подпишитесь на каналы наших спонсоров ниже, "
    "а затем нажмите <b>«✅ Проверить подписку»</b>.</blockquote>"
)


class SponsorCheckMiddleware(BaseMiddleware):
    """Регистрирует пользователя и блокирует доступ без подписки на спонсоров."""

    def __init__(
        self,
        user_repo: UserRepo,
        sponsor_service: SponsorService,
        admin_ids: tuple[int, ...],
    ) -> None:
        self._user_repo = user_repo
        self._sponsor_service = sponsor_service
        self._admin_ids = set(admin_ids)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        await self._user_repo.upsert_user(
            user_id=tg_user.id,
            username=tg_user.username,
            full_name=tg_user.full_name or "",
        )

        if tg_user.id in self._admin_ids:
            return await handler(event, data)

        if isinstance(event, CallbackQuery) and event.data == "check_subscription":
            return await handler(event, data)

        missing = await self._sponsor_service.get_unsubscribed(tg_user.id)
        if not missing:
            return await handler(event, data)

        kb = build_sponsor_keyboard(missing)
        if isinstance(event, Message):
            await event.answer(SUBSCRIPTION_TEXT, reply_markup=kb, parse_mode="HTML")
        elif isinstance(event, CallbackQuery):
            await event.answer("Сначала подпишитесь на каналы спонсоров!", show_alert=True)
            if event.message:
                await event.message.answer(SUBSCRIPTION_TEXT, reply_markup=kb, parse_mode="HTML")
        return None
