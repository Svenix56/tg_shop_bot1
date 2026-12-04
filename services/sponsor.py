"""Сервис проверки обязательной подписки на ТГК спонсоров."""

from __future__ import annotations

import logging
from typing import Any
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from database.repositories import SponsorChannel, SponsorRepo

logger = logging.getLogger(__name__)

SUBSCRIBED_STATUSES = {"member", "administrator", "creator"}


def _normalize_chat_id(chat_id: str) -> int | str:
    raw = chat_id.strip()
    if raw.lstrip("-").isdigit():
        return int(raw)
    return raw


def is_member_subscribed(member: Any) -> bool:
    """Определяет по объекту ChatMember, подписан ли пользователь на канал."""
    status = getattr(member, "status", None)
    if hasattr(status, "value"):
        status = status.value
    if status in SUBSCRIBED_STATUSES:
        return True
    if status == "restricted":
        return bool(getattr(member, "is_member", False))
    return False


class SponsorService:
    """Проверяет подписку пользователя на все активные каналы спонсоров."""

    def __init__(self, bot: Bot, sponsor_repo: SponsorRepo) -> None:
        self._bot = bot
        self._repo = sponsor_repo

    async def get_unsubscribed(self, user_id: int) -> list[SponsorChannel]:
        channels = await self._repo.list_channels(only_active=True)
        missing: list[SponsorChannel] = []

        for channel in channels:
            try:
                member = await self._bot.get_chat_member(
                    chat_id=_normalize_chat_id(channel.chat_id),
                    user_id=user_id,
                )
            except (TelegramBadRequest, TelegramForbiddenError) as exc:
                logger.warning(
                    "Не удалось проверить подписку user_id=%s на канал %s (%s): %s",
                    user_id,
                    channel.title,
                    channel.chat_id,
                    exc,
                )
                continue

            if not is_member_subscribed(member):
                missing.append(channel)

        return missing
