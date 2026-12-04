"""Хэндлеры админ-панели."""

from __future__ import annotations

from pathlib import Path
from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, TelegramObject

from config import Settings
from database.repositories import (
    OrderRepo,
    PackageRepo,
    SettingsRepo,
    SponsorRepo,
    UserRepo,
    rub_to_kopeks,
)
from keyboards.user_kb import BTN_ADMIN
from keyboards.admin_kb import (
    build_admin_menu_kb,
    build_back_admin_kb,
    build_broadcast_confirm_kb,
    build_catalog_admin_kb,
    build_fragment_admin_kb,
    build_package_detail_kb,
    build_packages_list_kb,
    build_prices_kb,
    build_sponsors_manage_kb,
    build_yookassa_admin_kb,
)
from services.admin_actions import complete_manual_order, refund_manual_order, run_broadcast
from services.env_sync import update_env_file
from services.fragment import FragmentClient
from services.orders import build_manual_order_admin_kb, format_order_title
from services.yookassa import YooKassaClient, YooKassaError


class AdminFilter(BaseFilter):
    """Пропускает только пользователей из settings.admin_ids."""

    async def __call__(self, event: TelegramObject, settings: Settings) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and user.id in settings.admin_ids


router = Router(name="admin")
router.message.filter(AdminFilter())
router.callback_query.filter(AdminFilter())


class AdminStates(StatesGroup):
    sponsor_chat_id = State()
    sponsor_title = State()
    sponsor_invite = State()
    editing_price = State()
    pkg_add_qty = State()
    pkg_add_title = State()
    pkg_add_price = State()
    pkg_edit_price = State()
    yk_shop_id = State()
    yk_secret_key = State()
    yk_return_url = State()
    frag_hash = State()
    frag_cookies = State()
    frag_mnemonic = State()
    frag_ton_api_key = State()
    broadcast_text = State()
    broadcast_confirm = State()


PRICE_LABELS = {
    "star_price_rub": "Цена за 1 ⭐ (в ₽, например 1.95)",
    "premium_3m_rub": "Цена TG Premium 3 мес. (базовая, в ₽)",
    "premium_6m_rub": "Цена TG Premium 6 мес. (базовая, в ₽)",
    "premium_12m_rub": "Цена TG Premium 12 мес. (базовая, в ₽)",
    "min_stars": "Минимальное количество Stars (целое число)",
    "max_stars": "Максимальное количество Stars (целое число)",
}


def _mask_secret(value: str) -> str:
    if not value:
        return "не задан"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}***{value[-4:]}"


async def _yookassa_status_text(
    yookassa_client: YooKassaClient,
    settings_repo: SettingsRepo,
) -> str:
    secret_db = await settings_repo.get("yookassa_secret_key", "") or ""
    status = "✅ Настроена" if yookassa_client.is_configured else "⛔ Не настроена"
    return (
        "💳 <b>Настройки API ЮKassa</b>\n\n"
        f"Статус: <b>{status}</b>\n"
        f"Shop ID: <code>{yookassa_client.shop_id or 'не задан'}</code>\n"
        f"Secret Key: <code>{_mask_secret(secret_db)}</code>\n"
        f"Return URL: <code>{yookassa_client.default_return_url}</code>\n\n"
        "После сохранения ключи сразу применяются в работе и записываются в <code>.env</code>."
    )


def _fragment_status_text(fragment_client: FragmentClient) -> str:
    status = "✅ Настроен (автовыдача активна)" if fragment_client.is_configured else "⛔ Не настроен (работает ручная выдача)"
    cookies_state = "✅ заданы" if fragment_client.has_cookies else "не заданы"
    words = fragment_client.mnemonic_words_count
    mnemonic_state = f"✅ задана ({words} слов)" if words else "не задана"
    api_key_state = "✅ задан" if fragment_client.has_ton_api_key else "не задан (Toncenter public)"
    return (
        "⚡ <b>Настройки API Fragment + TON</b>\n\n"
        f"<blockquote>Статус: <b>{status}</b>\n"
        f"Fragment Hash: <code>{_mask_secret(fragment_client.fragment_hash)}</code>\n"
        f"Fragment Cookies: <b>{cookies_state}</b>\n"
        f"TON Mnemonic: <b>{mnemonic_state}</b>\n"
        f"TON API Key: <b>{api_key_state}</b>\n"
        f"Версия кошелька: <code>{fragment_client.wallet_version}</code></blockquote>\n\n"
        "Все секретные сообщения автоматически удаляются из чата, сохраняются в БД и <code>.env</code>."
    )


@router.message(Command("admin"))
@router.message(F.text == BTN_ADMIN)
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🛠 <b>Панель администратора</b>\n\nВыберите раздел:",
        reply_markup=build_admin_menu_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:menu")
async def cb_admin_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.edit_text(
            "🛠 <b>Панель администратора</b>\n\nВыберите раздел:",
            reply_markup=build_admin_menu_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


# --- ТГК спонсоры ---


@router.callback_query(F.data == "admin:sponsors")
async def cb_admin_sponsors(callback: CallbackQuery, sponsor_repo: SponsorRepo) -> None:
    channels = await sponsor_repo.list_channels(only_active=False)
    text = (
        "📢 <b>ТГК спонсоры</b>\n\n"
        "Бот проверяет подписку на все активные (✅) каналы. "
        "Бот обязательно должен быть администратором этих каналов.\n\n"
        "Нажмите на канал, чтобы включить/выключить, или 🗑 для удаления:"
    )
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=build_sponsors_manage_kb(channels),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:sponsor_toggle:"))
async def cb_sponsor_toggle(callback: CallbackQuery, sponsor_repo: SponsorRepo) -> None:
    assert callback.data is not None
    channel_id = int(callback.data.split(":")[-1])
    await sponsor_repo.toggle_channel(channel_id)
    channels = await sponsor_repo.list_channels(only_active=False)
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=build_sponsors_manage_kb(channels))
    await callback.answer("Статус канала обновлён")


@router.callback_query(F.data.startswith("admin:sponsor_del:"))
async def cb_sponsor_delete(callback: CallbackQuery, sponsor_repo: SponsorRepo) -> None:
    assert callback.data is not None
    channel_id = int(callback.data.split(":")[-1])
    await sponsor_repo.delete_channel(channel_id)
    channels = await sponsor_repo.list_channels(only_active=False)
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=build_sponsors_manage_kb(channels))
    await callback.answer("Канал удалён")


@router.callback_query(F.data == "admin:sponsor_add")
async def cb_sponsor_add(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.sponsor_chat_id)
    if callback.message:
        await callback.message.edit_text(
            "📢 <b>Добавление канала спонсора (шаг 1/3)</b>\n\n"
            "Отправьте <code>@username</code> канала (например <code>@my_channel</code>) "
            "или числовой ID (например <code>-1001234567890</code>):",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.sponsor_chat_id)
async def msg_sponsor_chat_id(message: Message, state: FSMContext) -> None:
    chat_id = (message.text or "").strip()
    if not (chat_id.startswith("@") or chat_id.lstrip("-").isdigit()):
        await message.answer("Введите `@username` или числовой ID (например `-100...`).")
        return
    await state.update_data(chat_id=chat_id)
    await state.set_state(AdminStates.sponsor_title)
    await message.answer("Шаг 2/3: Введите название кнопки для этого канала (например `Наш канал`):")


@router.message(AdminStates.sponsor_title)
async def msg_sponsor_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Название не должно быть пустым.")
        return
    await state.update_data(title=title)
    await state.set_state(AdminStates.sponsor_invite)
    await message.answer("Шаг 3/3: Отправьте ссылку на канал (например `https://t.me/my_channel`):")


@router.message(AdminStates.sponsor_invite)
async def msg_sponsor_invite(
    message: Message,
    state: FSMContext,
    sponsor_repo: SponsorRepo,
) -> None:
    url = (message.text or "").strip()
    if not (url.startswith("https://t.me/") or url.startswith("http://t.me/")):
        await message.answer("Ссылка должна начинаться с `https://t.me/`.")
        return

    data = await state.get_data()
    await sponsor_repo.add_channel(data["chat_id"], data["title"], url)
    await state.clear()
    channels = await sponsor_repo.list_channels(only_active=False)
    await message.answer(
        "✅ Канал спонсора добавлен!",
        reply_markup=build_sponsors_manage_kb(channels),
    )


# --- Товары (пакеты Stars / Premium) и цены ---


@router.callback_query(F.data == "admin:catalog")
async def cb_admin_catalog(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "📦 <b>Товары и цены</b>\n\n"
            "Выберите раздел каталога или настройку курса:",
            reply_markup=build_catalog_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:pkg_list:"))
async def cb_admin_pkg_list(callback: CallbackQuery, package_repo: PackageRepo) -> None:
    assert callback.data is not None
    product_type = callback.data.split(":")[-1]
    packages = await package_repo.list_packages(product_type=product_type, only_active=False)
    title = "⭐ Пакеты TG Stars" if product_type == "stars" else "👑 Пакеты TG Premium"
    if callback.message:
        await callback.message.edit_text(
            f"<b>{title}</b>\n\nВыберите пакет для редактирования или добавьте новый:",
            reply_markup=build_packages_list_kb(product_type, packages),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:pkg_view:"))
async def cb_admin_pkg_view(callback: CallbackQuery, package_repo: PackageRepo) -> None:
    assert callback.data is not None
    pkg_id = int(callback.data.split(":")[-1])
    pkg = await package_repo.get_package(pkg_id)
    if pkg is None:
        await callback.answer("Пакет не найден", show_alert=True)
        return
    price_str = f"{pkg.price_rub:.2f} ₽" if pkg.price_rub is not None else "по курсу Stars"
    status_str = "✅ Активен" if pkg.is_active else "⛔ Скрыт"
    unit = "⭐" if pkg.product_type == "stars" else "мес."
    if callback.message:
        await callback.message.edit_text(
            f"📦 <b>Пакет: {pkg.title}</b>\n\n"
            f"Количество: <b>{pkg.quantity} {unit}</b>\n"
            f"Цена: <b>{price_str}</b>\n"
            f"Статус: <b>{status_str}</b>",
            reply_markup=build_package_detail_kb(pkg),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:pkg_toggle:"))
async def cb_admin_pkg_toggle(callback: CallbackQuery, package_repo: PackageRepo) -> None:
    assert callback.data is not None
    pkg_id = int(callback.data.split(":")[-1])
    pkg = await package_repo.toggle_package(pkg_id)
    if pkg is None:
        await callback.answer("Пакет не найден", show_alert=True)
        return
    await callback.answer("Статус обновлён")
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=build_package_detail_kb(pkg))


@router.callback_query(F.data.startswith("admin:pkg_del:"))
async def cb_admin_pkg_del(callback: CallbackQuery, package_repo: PackageRepo) -> None:
    assert callback.data is not None
    pkg_id = int(callback.data.split(":")[-1])
    pkg = await package_repo.get_package(pkg_id)
    if pkg is None:
        await callback.answer("Пакет не найден", show_alert=True)
        return
    product_type = pkg.product_type
    await package_repo.delete_package(pkg_id)
    packages = await package_repo.list_packages(product_type=product_type, only_active=False)
    await callback.answer("Пакет удалён")
    if callback.message:
        await callback.message.edit_text(
            "Пакет удалён. Обновлённый список:",
            reply_markup=build_packages_list_kb(product_type, packages),
        )


@router.callback_query(F.data.startswith("admin:pkg_price:"))
async def cb_admin_pkg_price(
    callback: CallbackQuery,
    state: FSMContext,
    package_repo: PackageRepo,
) -> None:
    assert callback.data is not None
    pkg_id = int(callback.data.split(":")[-1])
    pkg = await package_repo.get_package(pkg_id)
    if pkg is None:
        await callback.answer("Пакет не найден", show_alert=True)
        return
    await state.update_data(edit_pkg_id=pkg.id)
    await state.set_state(AdminStates.pkg_edit_price)
    hint = " (или введите <code>0</code> для расчёта по курсу)" if pkg.product_type == "stars" else ""
    if callback.message:
        await callback.message.edit_text(
            f"✏️ Введите новую цену в ₽ для <b>{pkg.title}</b>{hint}:",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.pkg_edit_price)
async def msg_admin_pkg_edit_price(
    message: Message,
    state: FSMContext,
    package_repo: PackageRepo,
) -> None:
    data = await state.get_data()
    pkg_id = int(data["edit_pkg_id"])
    pkg = await package_repo.get_package(pkg_id)
    if pkg is None:
        await state.clear()
        await message.answer("Пакет не найден.")
        return

    raw = (message.text or "").replace(",", ".").strip()
    try:
        val = float(raw)
    except ValueError:
        await message.answer("Введите корректное число, например `199` или `0`.")
        return

    if val == 0 and pkg.product_type == "stars":
        price_kopeks: int | None = None
    elif val > 0:
        price_kopeks = rub_to_kopeks(val)
    else:
        await message.answer("Цена должна быть больше 0.")
        return

    updated = await package_repo.update_price(pkg_id, price_kopeks)
    await state.clear()
    assert updated is not None
    await message.answer(
        f"✅ Цена для <b>{updated.title}</b> обновлена!",
        reply_markup=build_package_detail_kb(updated),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin:pkg_add:"))
async def cb_admin_pkg_add(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None
    product_type = callback.data.split(":")[-1]
    await state.update_data(add_pkg_type=product_type)
    await state.set_state(AdminStates.pkg_add_qty)
    prompt = (
        "Введите количество Stars (целое число, например `2500`):"
        if product_type == "stars"
        else "Введите срок TG Premium в месяцах (целое число, например `1` или `24`):"
    )
    if callback.message:
        await callback.message.edit_text(
            f"➕ <b>Добавление пакета (шаг 1/3)</b>\n\n{prompt}",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.pkg_add_qty)
async def msg_admin_pkg_add_qty(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit() or int(raw) <= 0:
        await message.answer("Введите положительное целое число.")
        return
    await state.update_data(add_pkg_qty=int(raw))
    await state.set_state(AdminStates.pkg_add_title)
    await message.answer(
        "Шаг 2/3: Введите название кнопки (например `2500 ⭐ (выгодно)`) "
        "или отправьте `-` для стандартного названия:"
    )


@router.message(AdminStates.pkg_add_title)
async def msg_admin_pkg_add_title(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    qty = int(data["add_pkg_qty"])
    p_type = str(data["add_pkg_type"])
    raw = (message.text or "").strip()
    if not raw or raw == "-":
        title = f"{qty} ⭐" if p_type == "stars" else f"{qty} мес."
    else:
        title = raw
    await state.update_data(add_pkg_title=title)
    await state.set_state(AdminStates.pkg_add_price)
    if p_type == "stars":
        await message.answer(
            "Шаг 3/3: Введите фиксированную цену в ₽ или `0` для автоматического расчёта по курсу:"
        )
    else:
        await message.answer("Шаг 3/3: Введите цену пакета в ₽ (например `499`):")


@router.message(AdminStates.pkg_add_price)
async def msg_admin_pkg_add_price(
    message: Message,
    state: FSMContext,
    package_repo: PackageRepo,
) -> None:
    data = await state.get_data()
    p_type = str(data["add_pkg_type"])
    qty = int(data["add_pkg_qty"])
    title = str(data["add_pkg_title"])
    raw = (message.text or "").replace(",", ".").strip()
    try:
        val = float(raw)
    except ValueError:
        await message.answer("Введите число, например `499` или `0`.")
        return

    if val == 0 and p_type == "stars":
        price_kopeks: int | None = None
    elif val > 0:
        price_kopeks = rub_to_kopeks(val)
    else:
        await message.answer("Цена должна быть больше 0.")
        return

    await package_repo.upsert_package(p_type, title, qty, price_kopeks)
    await state.clear()
    packages = await package_repo.list_packages(product_type=p_type, only_active=False)
    await message.answer(
        f"✅ Пакет <b>{title}</b> добавлен!",
        reply_markup=build_packages_list_kb(p_type, packages),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:prices")
async def cb_admin_prices(callback: CallbackQuery, settings_repo: SettingsRepo) -> None:
    prices = await settings_repo.get_all()
    if callback.message:
        await callback.message.edit_text(
            "⚙️ <b>Курс Stars и базовые цены</b>\n\nНажмите на параметр, чтобы изменить его:",
            reply_markup=build_prices_kb(prices),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:price:"))
async def cb_admin_edit_price(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None
    key = callback.data.split(":")[-1]
    if key not in PRICE_LABELS:
        await callback.answer("Неизвестный параметр", show_alert=True)
        return
    await state.update_data(price_key=key)
    await state.set_state(AdminStates.editing_price)
    if callback.message:
        await callback.message.edit_text(
            f"✏️ Введите новое значение для:\n<b>{PRICE_LABELS[key]}</b>",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.editing_price)
async def msg_admin_save_price(
    message: Message,
    state: FSMContext,
    settings_repo: SettingsRepo,
) -> None:
    data = await state.get_data()
    key = str(data.get("price_key", ""))
    raw = (message.text or "").replace(",", ".").strip()
    try:
        if key in ("min_stars", "max_stars"):
            val_int = int(raw)
            if val_int <= 0:
                raise ValueError
            formatted = str(val_int)
        else:
            val_float = float(raw)
            if val_float <= 0:
                raise ValueError
            formatted = f"{val_float:.2f}"
    except ValueError:
        await message.answer("Введите корректное положительное число.")
        return

    await settings_repo.set(key, formatted)
    await state.clear()
    prices = await settings_repo.get_all()
    await message.answer(
        "✅ Настройка обновлена!",
        reply_markup=build_prices_kb(prices),
    )


# --- API ЮKassa ---


@router.callback_query(F.data == "admin:yookassa")
async def cb_admin_yookassa(
    callback: CallbackQuery,
    yookassa_client: YooKassaClient,
    settings_repo: SettingsRepo,
) -> None:
    text = await _yookassa_status_text(yookassa_client, settings_repo)
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=build_yookassa_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "admin:yk_set_keys")
async def cb_admin_yk_set_keys(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.yk_shop_id)
    if callback.message:
        await callback.message.edit_text(
            "🔑 <b>Настройка ЮKassa (шаг 1/2)</b>\n\n"
            "Отправьте ваш <code>Shop ID</code> из личного кабинета ЮKassa:",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.yk_shop_id)
async def msg_admin_yk_shop_id(message: Message, state: FSMContext) -> None:
    shop_id = (message.text or "").strip()
    if not shop_id:
        await message.answer("Shop ID не должен быть пустым.")
        return
    await state.update_data(yk_shop_id=shop_id)
    await state.set_state(AdminStates.yk_secret_key)
    await message.answer(
        "Шаг 2/2: Отправьте <code>Secret Key</code> (сообщение с ключом будет сразу удалено из чата):",
        parse_mode="HTML",
    )


@router.message(AdminStates.yk_secret_key)
async def msg_admin_yk_secret_key(
    message: Message,
    state: FSMContext,
    yookassa_client: YooKassaClient,
    settings_repo: SettingsRepo,
    env_path: Path,
) -> None:
    secret_key = (message.text or "").strip()
    try:
        await message.delete()
    except Exception:
        pass

    if not secret_key:
        await message.answer("Secret Key не должен быть пустым.")
        return

    data = await state.get_data()
    shop_id = str(data["yk_shop_id"])
    await state.clear()

    await settings_repo.set("yookassa_shop_id", shop_id)
    await settings_repo.set("yookassa_secret_key", secret_key)
    yookassa_client.update_credentials(shop_id=shop_id, secret_key=secret_key)
    update_env_file(
        env_path,
        {"YOOKASSA_SHOP_ID": shop_id, "YOOKASSA_SECRET_KEY": secret_key},
    )

    text = await _yookassa_status_text(yookassa_client, settings_repo)
    await message.answer(
        f"✅ Ключи ЮKassa сохранены в БД и <code>.env</code>!\n\n{text}",
        reply_markup=build_yookassa_admin_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:yk_set_url")
async def cb_admin_yk_set_url(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.yk_return_url)
    if callback.message:
        await callback.message.edit_text(
            "🔗 Отправьте новый <code>Return URL</code> (куда вернётся пользователь после оплаты картой, например <code>https://t.me/your_bot</code>):",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.yk_return_url)
async def msg_admin_yk_return_url(
    message: Message,
    state: FSMContext,
    yookassa_client: YooKassaClient,
    settings_repo: SettingsRepo,
    env_path: Path,
) -> None:
    url = (message.text or "").strip()
    if not (url.startswith("https://") or url.startswith("http://")):
        await message.answer("URL должен начинаться с `https://` или `http://`.")
        return

    await state.clear()
    await settings_repo.set("yookassa_return_url", url)
    yookassa_client.update_credentials(
        shop_id=yookassa_client.shop_id,
        secret_key=await settings_repo.get("yookassa_secret_key", "") or "",
        return_url=url,
    )
    update_env_file(env_path, {"YOOKASSA_RETURN_URL": url})
    text = await _yookassa_status_text(yookassa_client, settings_repo)
    await message.answer(
        f"✅ Return URL обновлён!\n\n{text}",
        reply_markup=build_yookassa_admin_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:yk_test")
async def cb_admin_yk_test(
    callback: CallbackQuery,
    yookassa_client: YooKassaClient,
) -> None:
    try:
        info = await yookassa_client.check_connection()
    except YooKassaError as exc:
        await callback.answer(f"❌ Ошибка: {exc}", show_alert=True)
        return
    account_id = info.get("account_id", yookassa_client.shop_id)
    status = info.get("status", "ok")
    methods = ", ".join(info.get("payment_methods", [])) or "уточняйте в ЛК"
    await callback.answer(
        f"✅ Подключение успешно!\nShop: {account_id}\nСтатус: {status}\nМетоды: {methods}",
        show_alert=True,
    )


# --- API Fragment + TON ---


@router.callback_query(F.data == "admin:fragment")
async def cb_admin_fragment(
    callback: CallbackQuery,
    fragment_client: FragmentClient,
) -> None:
    if callback.message:
        await callback.message.edit_text(
            _fragment_status_text(fragment_client),
            reply_markup=build_fragment_admin_kb(fragment_client.wallet_version),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "admin:frag_set_keys")
async def cb_admin_frag_set_keys(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.frag_hash)
    if callback.message:
        await callback.message.edit_text(
            "🔑 <b>Настройка Fragment + TON (шаг 1/3)</b>\n\n"
            "Отправьте <code>FRAGMENT_HASH</code> (значение параметра <code>hash=...</code> "
            "из запроса <code>fragment.com/api?hash=...</code> в DevTools браузера):",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.frag_hash)
async def msg_admin_frag_hash(message: Message, state: FSMContext) -> None:
    frag_hash = (message.text or "").strip()
    if not frag_hash:
        await message.answer("Hash не должен быть пустым.")
        return
    await state.update_data(frag_hash=frag_hash)
    await state.set_state(AdminStates.frag_cookies)
    await message.answer(
        "Шаг 2/3: Отправьте строку <code>Cookie</code> с сайта fragment.com "
        "(сообщение будет сразу удалено из чата):",
        parse_mode="HTML",
    )


@router.message(AdminStates.frag_cookies)
async def msg_admin_frag_cookies(message: Message, state: FSMContext) -> None:
    cookies = (message.text or "").strip()
    try:
        await message.delete()
    except Exception:
        pass
    if not cookies:
        await message.answer("Cookies не должны быть пустыми.")
        return
    await state.update_data(frag_cookies=cookies)
    await state.set_state(AdminStates.frag_mnemonic)
    await message.answer(
        "Шаг 3/3: Отправьте seed-фразу TON-кошелька (24 или 12 слов через пробел). "
        "Сообщение с фразой будет сразу удалено из чата:",
    )


@router.message(AdminStates.frag_mnemonic)
async def msg_admin_frag_mnemonic(
    message: Message,
    state: FSMContext,
    fragment_client: FragmentClient,
    settings_repo: SettingsRepo,
    env_path: Path,
) -> None:
    mnemonic = " ".join((message.text or "").strip().split())
    try:
        await message.delete()
    except Exception:
        pass
    words = len(mnemonic.split()) if mnemonic else 0
    if words not in (12, 24):
        await message.answer(
            f"Получено слов: {words}. Отправьте корректную seed-фразу из 24 или 12 слов."
        )
        return

    data = await state.get_data()
    frag_hash = str(data["frag_hash"])
    frag_cookies = str(data["frag_cookies"])
    await state.clear()

    await settings_repo.set("fragment_hash", frag_hash)
    await settings_repo.set("fragment_cookies", frag_cookies)
    await settings_repo.set("ton_mnemonic", mnemonic)

    fragment_client.update_credentials(
        fragment_hash=frag_hash,
        fragment_cookies=frag_cookies,
        ton_mnemonic=mnemonic,
    )
    update_env_file(
        env_path,
        {
            "FRAGMENT_HASH": frag_hash,
            "FRAGMENT_COOKIES": frag_cookies,
            "TON_MNEMONIC": mnemonic,
        },
    )

    await message.answer(
        f"✅ Настройки Fragment + TON сохранены в БД и <code>.env</code>!\n\n"
        f"{_fragment_status_text(fragment_client)}",
        reply_markup=build_fragment_admin_kb(fragment_client.wallet_version),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:frag_toggle_wallet")
async def cb_admin_frag_toggle_wallet(
    callback: CallbackQuery,
    fragment_client: FragmentClient,
    settings_repo: SettingsRepo,
    env_path: Path,
) -> None:
    new_ver = "v5r1" if fragment_client.wallet_version == "v4r2" else "v4r2"
    await settings_repo.set("ton_wallet_version", new_ver)
    fragment_client.update_credentials(wallet_version=new_ver)
    update_env_file(env_path, {"TON_WALLET_VERSION": new_ver})

    if callback.message:
        await callback.message.edit_text(
            _fragment_status_text(fragment_client),
            reply_markup=build_fragment_admin_kb(fragment_client.wallet_version),
            parse_mode="HTML",
        )
    await callback.answer(f"Версия кошелька: {new_ver}")


@router.callback_query(F.data == "admin:frag_set_apikey")
async def cb_admin_frag_set_apikey(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.frag_ton_api_key)
    if callback.message:
        await callback.message.edit_text(
            "🔐 Отправьте <code>TON_API_KEY</code> (с tonconsole.com) или <code>-</code> для сброса "
            "(сообщение будет удалено):",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.frag_ton_api_key)
async def msg_admin_frag_apikey(
    message: Message,
    state: FSMContext,
    fragment_client: FragmentClient,
    settings_repo: SettingsRepo,
    env_path: Path,
) -> None:
    raw = (message.text or "").strip()
    try:
        await message.delete()
    except Exception:
        pass
    api_key = "" if raw == "-" else raw
    await state.clear()

    await settings_repo.set("ton_api_key", api_key)
    fragment_client.update_credentials(ton_api_key=api_key)
    update_env_file(env_path, {"TON_API_KEY": api_key})

    await message.answer(
        f"✅ TON API Key обновлён!\n\n{_fragment_status_text(fragment_client)}",
        reply_markup=build_fragment_admin_kb(fragment_client.wallet_version),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:frag_test")
async def cb_admin_frag_test(
    callback: CallbackQuery,
    fragment_client: FragmentClient,
) -> None:
    try:
        info = await fragment_client.check_connection()
    except Exception as exc:
        await callback.answer(f"❌ Ошибка: {exc}", show_alert=True)
        return
    await callback.answer(
        f"✅ Fragment отвечает!\n"
        f"Кошелёк: {info['wallet_version']} ({info['words']} слов)\n"
        f"Тест получателя пройден.",
        show_alert=True,
    )


# --- Ручные заказы, статистика, рассылка ---


@router.callback_query(F.data == "admin:manual_orders")
async def cb_admin_manual_orders(callback: CallbackQuery, order_repo: OrderRepo) -> None:
    pending = await order_repo.list_orders_by_status("manual_pending", limit=10)
    await callback.answer()
    if not callback.message:
        return
    if not pending:
        await callback.message.edit_text(
            "🕒 <b>Ручные заказы</b>\n\nОчередь пуста — все заказы обработаны!",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
        return

    await callback.message.edit_text(
        f"🕒 <b>Заказы в очереди на ручную выдачу ({len(pending)}):</b>",
        reply_markup=build_back_admin_kb(),
        parse_mode="HTML",
    )
    for order in pending:
        await callback.message.answer(
            f"📦 <b>Заказ #{order.id}</b>\n"
            f"Товар: <b>{format_order_title(order)}</b>\n"
            f"Получатель: <code>{order.target_username}</code>\n"
            f"Сумма: <b>{order.amount_rub:.2f} ₽</b>\n"
            f"Причина: <i>{order.error_message or '-'}</i>",
            reply_markup=build_manual_order_admin_kb(order.id),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("admin:order_done:"))
async def cb_admin_order_done(
    callback: CallbackQuery,
    order_repo: OrderRepo,
    bot: Bot,
) -> None:
    assert callback.data is not None
    order_id = int(callback.data.split(":")[-1])
    ok, _ = await complete_manual_order(order_repo, order_id, bot=bot)
    if not ok:
        await callback.answer("Заказ уже обработан или не найден.", show_alert=True)
        return
    await callback.answer("✅ Заказ отмечен как выполненный!")
    if callback.message:
        await callback.message.edit_text(f"✅ Заказ #{order_id} отмечен выполненным.")


@router.callback_query(F.data.startswith("admin:order_refund:"))
async def cb_admin_order_refund(
    callback: CallbackQuery,
    order_repo: OrderRepo,
    user_repo: UserRepo,
    bot: Bot,
) -> None:
    assert callback.data is not None
    order_id = int(callback.data.split(":")[-1])
    ok, _ = await refund_manual_order(order_repo, user_repo, order_id, bot=bot)
    if not ok:
        await callback.answer("Заказ уже обработан или не найден.", show_alert=True)
        return
    await callback.answer("↩️ Заказ отменён, средства возвращены на баланс!")
    if callback.message:
        await callback.message.edit_text(f"↩️ Заказ #{order_id} отменён с возвратом на баланс.")


@router.callback_query(F.data == "admin:stats")
async def cb_admin_stats(
    callback: CallbackQuery,
    user_repo: UserRepo,
    order_repo: OrderRepo,
) -> None:
    users_count = await user_repo.count_users()
    stats = await order_repo.get_stats()
    text = (
        "📊 <b>Статистика магазина</b>\n\n"
        f"👥 Пользователей: <b>{users_count}</b>\n"
        f"📦 Всего заказов: <b>{stats['total_orders']}</b>\n"
        f"✅ Выполнено: <b>{stats['completed_orders']}</b>\n"
        f"🕒 На ручной выдаче: <b>{stats['manual_pending_orders']}</b>\n"
        f"💰 Суммарная выручка: <b>{stats['revenue_rub']:.2f} ₽</b>"
    )
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "admin:broadcast")
async def cb_admin_broadcast(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.broadcast_text)
    if callback.message:
        await callback.message.edit_text(
            "📣 <b>Рассылка пользователям</b>\n\nОтправьте текст сообщения (поддерживается HTML):",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(AdminStates.broadcast_text)
async def msg_admin_broadcast_preview(message: Message, state: FSMContext) -> None:
    text = (message.html_text or message.text or "").strip()
    if not text:
        await message.answer("Текст рассылки не должен быть пустым.")
        return
    await state.update_data(broadcast_text=text)
    await state.set_state(AdminStates.broadcast_confirm)
    await message.answer(
        f"<b>Предпросмотр рассылки:</b>\n\n{text}",
        reply_markup=build_broadcast_confirm_kb(),
        parse_mode="HTML",
    )


@router.callback_query(AdminStates.broadcast_confirm, F.data == "admin:broadcast_send")
async def cb_admin_broadcast_send(
    callback: CallbackQuery,
    state: FSMContext,
    user_repo: UserRepo,
    bot: Bot,
) -> None:
    data = await state.get_data()
    text = str(data.get("broadcast_text", ""))
    await state.clear()
    await callback.answer("Рассылка запущена...")
    sent, failed = await run_broadcast(bot, user_repo, text)
    if callback.message:
        await callback.message.edit_text(
            f"📣 <b>Рассылка завершена!</b>\nДоставлено: <b>{sent}</b>\nОшибок: <b>{failed}</b>",
            reply_markup=build_back_admin_kb(),
            parse_mode="HTML",
        )
