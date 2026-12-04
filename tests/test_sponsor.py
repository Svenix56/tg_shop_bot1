"""Тесты проверки подписки на ТГК спонсоров и middleware."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from database import Database, SponsorRepo, UserRepo
from middlewares.sponsor_check import SponsorCheckMiddleware
from services.sponsor import SponsorService


@pytest.fixture
async def db():
    database = Database(":memory:")
    await database.connect()
    yield database
    await database.close()


async def test_sponsor_service_checks_statuses(db: Database) -> None:
    sponsors = SponsorRepo(db.conn)
    await sponsors.add_channel("@chan1", "Канал 1", "https://t.me/chan1")
    await sponsors.add_channel("@chan2", "Канал 2", "https://t.me/chan2")

    bot = AsyncMock()

    async def fake_get_chat_member(chat_id, user_id):
        if chat_id == "@chan1":
            return SimpleNamespace(status="member")
        return SimpleNamespace(status="left")

    bot.get_chat_member.side_effect = fake_get_chat_member
    service = SponsorService(bot, sponsors)

    missing = await service.get_unsubscribed(user_id=555)
    assert [c.chat_id for c in missing] == ["@chan2"]


async def test_sponsor_service_skips_unreachable_channel(db: Database) -> None:
    sponsors = SponsorRepo(db.conn)
    await sponsors.add_channel("-100123456", "Private", "https://t.me/+abc")

    bot = AsyncMock()
    bot.get_chat_member.side_effect = TelegramBadRequest(method=AsyncMock(), message="chat not found")
    service = SponsorService(bot, sponsors)

    missing = await service.get_unsubscribed(user_id=555)
    assert missing == []


async def test_middleware_blocks_unsubscribed_and_allows_admin(db: Database) -> None:
    sponsors = SponsorRepo(db.conn)
    users = UserRepo(db.conn)
    await sponsors.add_channel("@chan1", "Канал 1", "https://t.me/chan1")

    bot = AsyncMock()
    bot.get_chat_member.return_value = SimpleNamespace(status="left")
    service = SponsorService(bot, sponsors)

    middleware = SponsorCheckMiddleware(
        user_repo=users,
        sponsor_service=service,
        admin_ids=(999,),
    )

    called = False

    async def handler(event, data):
        nonlocal called
        called = True
        return "ok"

    # Обычный пользователь без подписки блокируется
    msg = AsyncMock(spec=Message)
    msg.answer = AsyncMock()
    user_event = SimpleNamespace(id=101, is_bot=False, username="u101", full_name="User 101")
    res = await middleware(handler, msg, {"event_from_user": user_event})
    assert res is None
    assert called is False
    msg.answer.assert_awaited_once()

    # Проверка что пользователь записался в БД
    db_user = await users.get_user(101)
    assert db_user is not None

    # Кнопка check_subscription пропускается к своему хэндлеру
    cb = AsyncMock(spec=CallbackQuery)
    cb.data = "check_subscription"
    res_cb = await middleware(handler, cb, {"event_from_user": user_event})
    assert res_cb == "ok"
    assert called is True

    # Админ пропускается всегда
    called = False
    admin_event = SimpleNamespace(id=999, is_bot=False, username="adm", full_name="Admin")
    res_adm = await middleware(handler, msg, {"event_from_user": admin_event})
    assert res_adm == "ok"
    assert called is True
