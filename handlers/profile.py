"""Хэндлер профиля пользователя и истории заказов."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database.repositories import OrderRepo, UserRepo
from keyboards.user_kb import BTN_PROFILE, build_profile_kb

router = Router(name="profile")

STATUS_LABELS = {
    "awaiting_payment": "⏳ Ожидает оплаты",
    "paid": "💳 Оплачен",
    "processing": "⚙️ Выдаётся",
    "completed": "✅ Выполнен",
    "manual_pending": "🕒 Передан менеджеру",
    "canceled": "❌ Отменён",
    "refunded": "↩️ Возврат на баланс",
}


async def _build_profile_text(
    user_id: int,
    user_repo: UserRepo,
    order_repo: OrderRepo,
) -> str:
    user = await user_repo.get_user(user_id)
    balance = user.balance_rub if user else 0.0
    orders = await order_repo.list_user_orders(user_id, limit=5)

    lines = [
        "👤 <b>Ваш профиль</b>\n",
        f"<blockquote>ID: <code>{user_id}</code>\n💰 Баланс: <b>{balance:.2f} ₽</b></blockquote>\n",
        "📦 <b>Последние заказы:</b>",
    ]
    if not orders:
        lines.append("<i>Заказов пока нет.</i>")
    else:
        for order in orders:
            title = (
                f"{order.quantity} ⭐ Stars"
                if order.product_type == "stars"
                else f"TG Premium ({order.quantity} мес.)"
            )
            st = STATUS_LABELS.get(order.status, order.status)
            lines.append(
                f"• <b>#{order.id}</b> — {title} для <code>{order.target_username}</code> "
                f"(<b>{order.amount_rub:.2f} ₽</b>) · {st}"
            )
    return "\n".join(lines)


@router.message(F.text == BTN_PROFILE)
async def msg_profile_view(
    message: Message,
    state: FSMContext,
    user_repo: UserRepo,
    order_repo: OrderRepo,
) -> None:
    await state.clear()
    assert message.from_user is not None
    text = await _build_profile_text(message.from_user.id, user_repo, order_repo)
    await message.answer(text, reply_markup=build_profile_kb(), parse_mode="HTML")


@router.callback_query(F.data == "profile:view")
async def cb_profile_view(
    callback: CallbackQuery,
    user_repo: UserRepo,
    order_repo: OrderRepo,
) -> None:
    text = await _build_profile_text(callback.from_user.id, user_repo, order_repo)
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=build_profile_kb(),
            parse_mode="HTML",
        )
    await callback.answer()
