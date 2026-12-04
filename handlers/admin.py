"""Хэндлеры админ-панели."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, TelegramObject

from config import Settings
from database.repositories import OrderRepo, SettingsRepo, SponsorRepo, UserRepo
from keyboards.admin_kb import (
    build_admin_menu_kb,
    build_back_admin_kb,
    build_broadcast_confirm_kb,
    build_prices_kb,
    build_sponsors_manage_kb,
)
from services.admin_actions import complete_manual_order, refund_manual_order, run_broadcast
from services.orders import build_manual_order_admin_kb, format_order_title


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
    broadcast_text = State()
    broadcast_confirm = State()


PRICE_LABELS = {
    "star_price_rub": "Цена за 1 ⭐ (в ₽, например 1.95)",
    "premium_3m_rub": "Цена TG Premium 3 мес. (в ₽)",
    "premium_6m_rub": "Цена TG Premium 6 мес. (в ₽)",
    "premium_12m_rub": "Цена TG Premium 12 мес. (в ₽)",
    "min_stars": "Минимальное количество Stars (целое число)",
    "max_stars": "Максимальное количество Stars (целое число)",
}


@router.message(Command("admin"))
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


@router.callback_query(F.data == "admin:prices")
async def cb_admin_prices(callback: CallbackQuery, settings_repo: SettingsRepo) -> None:
    prices = await settings_repo.get_all()
    if callback.message:
        await callback.message.edit_text(
            "💰 <b>Цены и лимиты</b>\n\nНажмите на параметр, чтобы изменить его:",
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
