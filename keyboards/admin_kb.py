"""Клавиатуры для админ-панели."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.repositories import SponsorChannel


def build_admin_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📢 ТГК спонсоры", callback_data="admin:sponsors"),
        InlineKeyboardButton(text="💰 Цены и лимиты", callback_data="admin:prices"),
    )
    builder.row(
        InlineKeyboardButton(text="🕒 Ручные заказы", callback_data="admin:manual_orders"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats"),
    )
    builder.row(InlineKeyboardButton(text="📣 Рассылка", callback_data="admin:broadcast"))
    builder.row(InlineKeyboardButton(text="🏠 В меню магазина", callback_data="main_menu"))
    return builder.as_markup()


def build_sponsors_manage_kb(channels: list[SponsorChannel]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for ch in channels:
        status_icon = "✅" if ch.is_active else "⛔"
        builder.row(
            InlineKeyboardButton(
                text=f"{status_icon} {ch.title}",
                callback_data=f"admin:sponsor_toggle:{ch.id}",
            ),
            InlineKeyboardButton(
                text="🗑",
                callback_data=f"admin:sponsor_del:{ch.id}",
            ),
        )
    builder.row(InlineKeyboardButton(text="➕ Добавить канал", callback_data="admin:sponsor_add"))
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_prices_kb(prices: dict[str, str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    items = [
        ("star_price_rub", f"⭐ 1 Star: {prices.get('star_price_rub', '1.85')} ₽"),
        ("premium_3m_rub", f"👑 Prem 3 мес.: {prices.get('premium_3m_rub', '1290')} ₽"),
        ("premium_6m_rub", f"👑 Prem 6 мес.: {prices.get('premium_6m_rub', '1890')} ₽"),
        ("premium_12m_rub", f"👑 Prem 12 мес.: {prices.get('premium_12m_rub', '3290')} ₽"),
        ("min_stars", f"⬇️ Мин. Stars: {prices.get('min_stars', '50')}"),
        ("max_stars", f"⬆️ Макс. Stars: {prices.get('max_stars', '10000')}"),
    ]
    for key, label in items:
        builder.row(InlineKeyboardButton(text=label, callback_data=f"admin:price:{key}"))
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_broadcast_confirm_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🚀 Отправить всем", callback_data="admin:broadcast_send"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="admin:menu"),
    )
    return builder.as_markup()


def build_back_admin_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()
