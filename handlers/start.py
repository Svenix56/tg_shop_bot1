"""Базовые хэндлеры: /start, главное меню и проверка подписки."""

from __future__ import annotations

from html import escape
from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from database.repositories import UserRepo
from keyboards.user_kb import (
    build_bottom_menu_kb,
    build_main_menu_kb,
    build_sponsor_keyboard,
)
from middlewares.sponsor_check import SUBSCRIPTION_TEXT
from services.sponsor import SponsorService

router = Router(name="start")


def _main_menu_text(full_name: str, balance_rub: float) -> str:
    safe_name = escape(full_name or "друг")
    return (
        f"👋 <b>Привет, {safe_name}!</b>\n\n"
        "<blockquote>⚡ Быстрая продажа <b>Telegram Stars</b> и <b>Telegram Premium</b>\n"
        "💳 Оплата по <b>СБП</b>, <b>банковской карте</b> (ЮKassa) или с баланса</blockquote>\n\n"
        f"💰 Ваш баланс: <b>{balance_rub:.2f} ₽</b>\n\n"
        "Выберите нужный раздел:"
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    user_repo: UserRepo,
    settings: Settings,
) -> None:
    await state.clear()
    assert message.from_user is not None
    user = await user_repo.get_user(message.from_user.id)
    balance = user.balance_rub if user else 0.0
    is_admin = message.from_user.id in settings.admin_ids
    await message.answer(
        "✨ <b>Магазин готов к работе!</b> Используйте меню ниже или кнопки под сообщением.",
        reply_markup=build_bottom_menu_kb(is_admin=is_admin),
        parse_mode="HTML",
    )
    await message.answer(
        _main_menu_text(message.from_user.full_name, balance),
        reply_markup=build_main_menu_kb(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "main_menu")
async def cb_main_menu(
    callback: CallbackQuery,
    state: FSMContext,
    user_repo: UserRepo,
    settings: Settings,
) -> None:
    await state.clear()
    user = await user_repo.get_user(callback.from_user.id)
    balance = user.balance_rub if user else 0.0
    is_admin = callback.from_user.id in settings.admin_ids
    text = _main_menu_text(callback.from_user.full_name, balance)
    if callback.message:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=build_main_menu_kb(is_admin=is_admin),
                parse_mode="HTML",
            )
        except Exception:
            await callback.message.answer(
                text,
                reply_markup=build_main_menu_kb(is_admin=is_admin),
                parse_mode="HTML",
            )
    await callback.answer()


@router.callback_query(F.data == "check_subscription")
async def cb_check_subscription(
    callback: CallbackQuery,
    sponsor_service: SponsorService,
    user_repo: UserRepo,
    settings: Settings,
) -> None:
    missing = await sponsor_service.get_unsubscribed(callback.from_user.id)
    if missing:
        await callback.answer(
            "Вы подписались не на все каналы! Подпишитесь и нажмите снова.",
            show_alert=True,
        )
        if callback.message:
            try:
                await callback.message.edit_text(
                    SUBSCRIPTION_TEXT,
                    reply_markup=build_sponsor_keyboard(missing),
                    parse_mode="HTML",
                )
            except Exception:
                pass
        return

    user = await user_repo.get_user(callback.from_user.id)
    balance = user.balance_rub if user else 0.0
    is_admin = callback.from_user.id in settings.admin_ids
    await callback.answer("✅ Подписка подтверждена!")
    if callback.message:
        await callback.message.answer(
            "✅ Доступ открыт! Быстрое меню закреплено внизу.",
            reply_markup=build_bottom_menu_kb(is_admin=is_admin),
            parse_mode="HTML",
        )
        await callback.message.edit_text(
            _main_menu_text(callback.from_user.full_name, balance),
            reply_markup=build_main_menu_kb(is_admin=is_admin),
            parse_mode="HTML",
        )
