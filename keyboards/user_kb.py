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


def build_topup_amounts_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="100 ₽", callback_data="topup:amount:100"),
        InlineKeyboardButton(text="300 ₽", callback_data="topup:amount:300"),
        InlineKeyboardButton(text="500 ₽", callback_data="topup:amount:500"),
    )
    builder.row(
        InlineKeyboardButton(text="1000 ₽", callback_data="topup:amount:1000"),
        InlineKeyboardButton(text="2500 ₽", callback_data="topup:amount:2500"),
        InlineKeyboardButton(text="✏️ Своя сумма", callback_data="topup:custom"),
    )
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_payment_methods_kb(
    prefix: str,
    include_balance: bool = False,
    balance_rub: float = 0.0,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if include_balance:
        builder.row(
            InlineKeyboardButton(
                text=f"💰 С баланса ({balance_rub:.2f} ₽)",
                callback_data=f"{prefix}:balance",
            )
        )
    builder.row(
        InlineKeyboardButton(text="📱 СБП (ЮKassa)", callback_data=f"{prefix}:sbp"),
        InlineKeyboardButton(text="💳 Карта (ЮKassa)", callback_data=f"{prefix}:bank_card"),
    )
    builder.row(InlineKeyboardButton(text="🏠 Отмена", callback_data="main_menu"))
    return builder.as_markup()


def build_invoice_kb(payment_id: int, pay_url: str | None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if pay_url:
        builder.row(InlineKeyboardButton(text="🔗 Перейти к оплате", url=pay_url))
    builder.row(
        InlineKeyboardButton(
            text="🔄 Проверить оплату",
            callback_data=f"pay:check:{payment_id}",
        )
    )
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_profile_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💳 Пополнить баланс", callback_data="topup:start"))
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_stars_packages_kb(price_per_star: float) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    packages = [50, 100, 250, 500, 1000]
    row_buttons = []
    for qty in packages:
        rub = round(qty * price_per_star, 2)
        row_buttons.append(
            InlineKeyboardButton(
                text=f"{qty} ⭐ ({rub:.0f} ₽)",
                callback_data=f"stars:qty:{qty}",
            )
        )
        if len(row_buttons) == 2:
            builder.row(*row_buttons)
            row_buttons = []
    if row_buttons:
        builder.row(*row_buttons)
    builder.row(InlineKeyboardButton(text="✏️ Своё количество", callback_data="stars:custom"))
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_premium_packages_kb(prices: dict[int, float]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for months in (3, 6, 12):
        price = prices[months]
        builder.row(
            InlineKeyboardButton(
                text=f"👑 {months} мес. — {price:.2f} ₽",
                callback_data=f"premium:months:{months}",
            )
        )
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_recipient_kb(own_username: str | None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if own_username:
        builder.row(
            InlineKeyboardButton(
                text=f"🙋 Себе (@{own_username})",
                callback_data="catalog:self_recipient",
            )
        )
    builder.row(InlineKeyboardButton(text="🏠 Отмена", callback_data="main_menu"))
    return builder.as_markup()
