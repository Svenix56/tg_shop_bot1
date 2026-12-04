"""Бизнес-операции администратора: закрытие и возврат ручных заказов, рассылка."""

from __future__ import annotations

import logging
from aiogram import Bot

from database.repositories import Order, OrderRepo, UserRepo
from services.orders import format_order_title

logger = logging.getLogger(__name__)


async def complete_manual_order(
    order_repo: OrderRepo,
    order_id: int,
    bot: Bot | None = None,
) -> tuple[bool, Order | None]:
    """Помечает ручной заказ выполненным и уведомляет покупателя."""
    order = await order_repo.get_order(order_id)
    if order is None or order.status != "manual_pending":
        return False, order

    updated = await order_repo.update_order_status(
        order.id,
        status="completed",
        external_tx_id="manual_admin",
        error_message=None,
    )
    if bot is not None and updated is not None:
        try:
            await bot.send_message(
                updated.user_id,
                f"✅ <b>Заказ #{updated.id} выполнен администратором!</b>\n"
                f"Товар: <b>{format_order_title(updated)}</b>\n"
                f"Получатель: <code>{updated.target_username}</code>",
                parse_mode="HTML",
            )
        except Exception as exc:
            logger.warning("Не удалось уведомить user_id=%s: %s", updated.user_id, exc)
    return True, updated


async def refund_manual_order(
    order_repo: OrderRepo,
    user_repo: UserRepo,
    order_id: int,
    bot: Bot | None = None,
) -> tuple[bool, Order | None]:
    """Отменяет ручной заказ и возвращает сумму на внутренний баланс пользователя."""
    order = await order_repo.get_order(order_id)
    if order is None or order.status != "manual_pending":
        return False, order

    await user_repo.add_balance(order.user_id, order.amount_kopeks)
    updated = await order_repo.update_order_status(
        order.id,
        status="refunded",
        error_message="Отменено администратором, средства возвращены на баланс",
    )
    if bot is not None and updated is not None:
        try:
            await bot.send_message(
                updated.user_id,
                f"↩️ <b>Заказ #{updated.id} отменён.</b>\n"
                f"На ваш внутренний баланс возвращено <b>{updated.amount_rub:.2f} ₽</b>.",
                parse_mode="HTML",
            )
        except Exception as exc:
            logger.warning("Не удалось уведомить user_id=%s: %s", updated.user_id, exc)
    return True, updated


async def run_broadcast(
    bot: Bot,
    user_repo: UserRepo,
    text: str,
) -> tuple[int, int]:
    """Рассылает сообщение всем активным пользователям и возвращает (sent, failed)."""
    user_ids = await user_repo.list_user_ids()
    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await bot.send_message(uid, text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    return sent, failed
