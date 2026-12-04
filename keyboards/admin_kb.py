"""Клавиатуры для админ-панели с поддержкой стилей Bot API."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.repositories import CatalogPackage, SponsorChannel


def build_admin_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📢 ТГК спонсоры",
            callback_data="admin:sponsors",
            style="primary",
        ),
        InlineKeyboardButton(
            text="📦 Товары и цены",
            callback_data="admin:catalog",
            style="primary",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="💳 API ЮKassa",
            callback_data="admin:yookassa",
            style="success",
        ),
        InlineKeyboardButton(
            text="⚡ API Fragment",
            callback_data="admin:fragment",
            style="success",
        ),
    )
    builder.row(
        InlineKeyboardButton(text="🕒 Ручные заказы", callback_data="admin:manual_orders"),
        InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats"),
    )
    builder.row(
        InlineKeyboardButton(text="📣 Рассылка", callback_data="admin:broadcast"),
        InlineKeyboardButton(text="🏠 В меню магазина", callback_data="main_menu"),
    )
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
                style="danger",
            ),
        )
    builder.row(
        InlineKeyboardButton(
            text="➕ Добавить канал",
            callback_data="admin:sponsor_add",
            style="primary",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_fragment_admin_kb(wallet_version: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔑 Ввести Hash, Cookies и Mnemonic",
            callback_data="admin:frag_set_keys",
            style="primary",
        )
    )
    builder.row(
        InlineKeyboardButton(text="🔐 Задать TON API Key", callback_data="admin:frag_set_apikey"),
        InlineKeyboardButton(
            text=f"⚙️ Кошелёк: {wallet_version}",
            callback_data="admin:frag_toggle_wallet",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🧪 Проверить Fragment",
            callback_data="admin:frag_test",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_catalog_admin_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="⭐ Пакеты Stars",
            callback_data="admin:pkg_list:stars",
            style="primary",
        ),
        InlineKeyboardButton(
            text="👑 Пакеты Premium",
            callback_data="admin:pkg_list:premium",
            style="primary",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="⚙️ Курс Stars и лимиты",
            callback_data="admin:prices",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_fragment_admin_kb(wallet_version: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔑 Ввести Hash, Cookies и Mnemonic",
            callback_data="admin:frag_set_keys",
            style="primary",
        )
    )
    builder.row(
        InlineKeyboardButton(text="🔐 Задать TON API Key", callback_data="admin:frag_set_apikey"),
        InlineKeyboardButton(
            text=f"⚙️ Кошелёк: {wallet_version}",
            callback_data="admin:frag_toggle_wallet",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🧪 Проверить Fragment",
            callback_data="admin:frag_test",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_packages_list_kb(
    product_type: str,
    packages: list[CatalogPackage],
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for pkg in packages:
        icon = "✅" if pkg.is_active else "⛔"
        price_str = f"{pkg.price_rub:.2f} ₽" if pkg.price_rub is not None else "по курсу"
        builder.row(
            InlineKeyboardButton(
                text=f"{icon} {pkg.title} — {price_str}",
                callback_data=f"admin:pkg_view:{pkg.id}",
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="➕ Добавить пакет",
            callback_data=f"admin:pkg_add:{product_type}",
            style="primary",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад к товарам", callback_data="admin:catalog"))
    return builder.as_markup()


def build_package_detail_kb(pkg: CatalogPackage) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    toggle_label = "⛔ Скрыть" if pkg.is_active else "✅ Включить"
    builder.row(
        InlineKeyboardButton(
            text="✏️ Изменить цену",
            callback_data=f"admin:pkg_price:{pkg.id}",
            style="primary",
        ),
        InlineKeyboardButton(text=toggle_label, callback_data=f"admin:pkg_toggle:{pkg.id}"),
    )
    builder.row(
        InlineKeyboardButton(
            text="🗑 Удалить пакет",
            callback_data=f"admin:pkg_del:{pkg.id}",
            style="danger",
        ),
        InlineKeyboardButton(text="🔙 К списку", callback_data=f"admin:pkg_list:{pkg.product_type}"),
    )
    return builder.as_markup()


def build_prices_kb(prices: dict[str, str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    items = [
        ("star_price_rub", f"⭐ 1 Star: {prices.get('star_price_rub', '1.85')} ₽"),
        ("min_stars", f"⬇️ Мин. Stars: {prices.get('min_stars', '50')}"),
        ("max_stars", f"⬆️ Макс. Stars: {prices.get('max_stars', '10000')}"),
        ("premium_3m_rub", f"👑 Prem 3 мес. (база): {prices.get('premium_3m_rub', '1290')} ₽"),
        ("premium_6m_rub", f"👑 Prem 6 мес. (база): {prices.get('premium_6m_rub', '1890')} ₽"),
        ("premium_12m_rub", f"👑 Prem 12 мес. (база): {prices.get('premium_12m_rub', '3290')} ₽"),
    ]
    for key, label in items:
        builder.row(InlineKeyboardButton(text=label, callback_data=f"admin:price:{key}"))
    builder.row(InlineKeyboardButton(text="🔙 Назад к товарам", callback_data="admin:catalog"))
    return builder.as_markup()


def build_yookassa_admin_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔑 Ввести Shop ID и Secret Key",
            callback_data="admin:yk_set_keys",
            style="primary",
        )
    )
    builder.row(
        InlineKeyboardButton(text="🔗 Изменить Return URL", callback_data="admin:yk_set_url"),
        InlineKeyboardButton(
            text="🧪 Проверить ЮKassa",
            callback_data="admin:yk_test",
            style="success",
        ),
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_fragment_admin_kb(wallet_version: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔑 Ввести Hash, Cookies и Mnemonic",
            callback_data="admin:frag_set_keys",
            style="primary",
        )
    )
    builder.row(
        InlineKeyboardButton(text="🔐 Задать TON API Key", callback_data="admin:frag_set_apikey"),
        InlineKeyboardButton(
            text=f"⚙️ Кошелёк: {wallet_version}",
            callback_data="admin:frag_toggle_wallet",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🧪 Проверить Fragment",
            callback_data="admin:frag_test",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_broadcast_confirm_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🚀 Отправить всем",
            callback_data="admin:broadcast_send",
            style="success",
        ),
        InlineKeyboardButton(
            text="❌ Отмена",
            callback_data="admin:menu",
            style="danger",
        ),
    )
    return builder.as_markup()


def build_back_admin_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()


def build_fragment_admin_kb(wallet_version: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔑 Ввести Hash, Cookies и Mnemonic",
            callback_data="admin:frag_set_keys",
            style="primary",
        )
    )
    builder.row(
        InlineKeyboardButton(text="🔐 Задать TON API Key", callback_data="admin:frag_set_apikey"),
        InlineKeyboardButton(
            text=f"⚙️ Кошелёк: {wallet_version}",
            callback_data="admin:frag_toggle_wallet",
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="🧪 Проверить Fragment",
            callback_data="admin:frag_test",
            style="success",
        )
    )
    builder.row(InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin:menu"))
    return builder.as_markup()
