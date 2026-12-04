"""Хэндлер профиля пользователя и истории заказов."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from database.repositories import OrderRepo, UserRepo
from keyboards.user_kb import build_profile_kb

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


@router.callback_query(F.data == "profile:view")
async def cb_profile_view(
    callback: CallbackQuery,
    user_repo: UserRepo,
    order_repo: OrderRepo,
) -> None:
    user = await user_repo.get_user(callback.from_user.id)
    balance = user.balance_rub if user else 0.0
    orders = await order_repo.list_user_orders(callback.from_user.id, limit=5)

    lines = [
        "👤 <b>Ваш профиль</b>",
        f"ID: <code>{callback.from_user.id}</code>",
        f"💰 Баланс: <b>{balance:.2f} ₽</b>\n",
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
                f"• #{order.id} — {title} для <code>{order.target_username}</code> "
                f"({order.amount_rub:.2f} ₽) — {st}"
            )

    if callback.message:
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=build_profile_kb(),
            parse_mode="HTML",
        )
    await callback.answer()
