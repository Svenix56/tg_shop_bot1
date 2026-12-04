"""Клавиатуры для пользовательской части бота."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.repositories import SponsorChannel


def build_sponsor_keyboard(channels: list[SponsorChannel]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for ch in channels:
        builder.row(
            InlineKeyboardButton(text=f"📢 {ch.title}", url=ch.invite_url)
        )
    builder.row(
        InlineKeyboardButton(
            text="✅ Проверить подписку",
            callback_data="check_subscription",
        )
    )
    return builder.as_markup()


def build_main_menu_kb(is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⭐ Купить TG Stars", callback_data="buy:stars"),
        InlineKeyboardButton(text="👑 Купить TG Premium", callback_data="buy:premium"),
    )
    builder.row(
        InlineKeyboardButton(text="💳 Пополнить баланс", callback_data="topup:start"),
        InlineKeyboardButton(text="👤 Профиль и заказы", callback_data="profile:view"),
    )
    if is_admin:
        builder.row(
            InlineKeyboardButton(text="🛠 Админ-панель", callback_data="admin:menu")
        )
    return builder.as_markup()


def build_back_to_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()
