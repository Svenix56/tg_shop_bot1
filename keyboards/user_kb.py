"""Клавиатуры для пользовательской части бота с поддержкой стилей Bot API."""

from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

from database.repositories import CatalogPackage, SponsorChannel


BTN_STARS = "⭐ Купить Stars"
BTN_PREMIUM = "👑 TG Premium"
BTN_TOPUP = "💳 Пополнить"
BTN_PROFILE = "👤 Профиль"
BTN_ADMIN = "🛠 Админ-панель"


def build_bottom_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Постоянная нижняя Reply-клавиатура быстрого доступа."""
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text=BTN_STARS, style="primary"),
        KeyboardButton(text=BTN_PREMIUM, style="primary"),
    )
    builder.row(
        KeyboardButton(text=BTN_TOPUP, style="success"),
        KeyboardButton(text=BTN_PROFILE),
    )
    if is_admin:
        builder.row(KeyboardButton(text=BTN_ADMIN, style="primary"))
    return builder.as_markup(resize_keyboard=True, is_persistent=True)


def build_sponsor_keyboard(channels: list[SponsorChannel]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for ch in channels:
        builder.row(
            InlineKeyboardButton(
                text=f"📢 {ch.title}",
                url=ch.invite_url,
                style="primary",
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="✅ Проверить подписку",
            callback_data="check_subscription",
            style="success",
        )
    )
    return builder.as_markup()


def build_main_menu_kb(is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="⭐ Купить TG Stars",
            callback_data="buy:stars",
            style="primary",
        ),
        InlineKeyboardButton(
            text="👑 Купить TG Premium",
            callback_data="buy:premium",
            style="primary",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="💳 Пополнить баланс",
            callback_data="topup:start",
            style="success",
        ),
        InlineKeyboardButton(text="👤 Профиль и заказы", callback_data="profile:view"),
    )
    if is_admin:
        builder.row(
            InlineKeyboardButton(
                text="🛠 Админ-панель",
                callback_data="admin:menu",
                style="primary",
            )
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
        InlineKeyboardButton(text="1 000 ₽", callback_data="topup:amount:1000"),
        InlineKeyboardButton(text="2 500 ₽", callback_data="topup:amount:2500"),
        InlineKeyboardButton(text="✏️ Своя сумма", callback_data="topup:custom", style="primary"),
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
                style="success",
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="📱 СБП (ЮKassa)",
            callback_data=f"{prefix}:sbp",
            style="primary",
        ),
        InlineKeyboardButton(
            text="💳 Карта (ЮKassa)",
            callback_data=f"{prefix}:bank_card",
            style="primary",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="❌ Отмена",
            callback_data="main_menu",
            style="danger",
        )
    )
    return builder.as_markup()


def build_invoice_kb(payment_id: int, pay_url: str | None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if pay_url:
        builder.row(
            InlineKeyboardButton(
                text="🔗 Перейти к оплате",
                url=pay_url,
                style="primary",
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="🔄 Проверить оплату",
            callback_data=f"pay:check:{payment_id}",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_profile_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="💳 Пополнить баланс",
            callback_data="topup:start",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_stars_packages_kb(packages: list[tuple[CatalogPackage, float]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    row_buttons: list[InlineKeyboardButton] = []
    for pkg, rub in packages:
        row_buttons.append(
            InlineKeyboardButton(
                text=f"{pkg.title} · {rub:.0f} ₽",
                callback_data=f"stars:qty:{pkg.quantity}",
            )
        )
        if len(row_buttons) == 2:
            builder.row(*row_buttons)
            row_buttons = []
    if row_buttons:
        builder.row(*row_buttons)
    builder.row(
        InlineKeyboardButton(
            text="✏️ Своё количество",
            callback_data="stars:custom",
            style="primary",
        )
    )
    builder.row(InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu"))
    return builder.as_markup()


def build_premium_packages_kb(packages: list[tuple[CatalogPackage, float]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for pkg, price in packages:
        builder.row(
            InlineKeyboardButton(
                text=f"👑 {pkg.title} — {price:.2f} ₽",
                callback_data=f"premium:months:{pkg.quantity}",
                style="primary",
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
                style="primary",
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="❌ Отмена",
            callback_data="main_menu",
            style="danger",
        )
    )
    return builder.as_markup()
