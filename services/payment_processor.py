"""Координатор платежей ЮKassa: создание счетов, поллинг и идемпотентное зачисление."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Awaitable, Callable
from aiogram import Bot

from database.repositories import OrderRepo, Payment, PaymentRepo, rub_to_kopeks
from services.yookassa import PaymentMethod, YooKassaClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PaymentSyncResult:
    payment: Payment
    status: str
    newly_succeeded: bool = False


class PaymentCoordinator:
    """Связывает ЮKassa API, таблицу payments, баланс и обработку оплаченных заказов."""

    def __init__(
        self,
        yookassa: YooKassaClient,
        payment_repo: PaymentRepo,
        order_repo: OrderRepo,
        bot: Bot | None = None,
        on_order_paid: Callable[[int], Awaitable[None]] | None = None,
    ) -> None:
        self._yookassa = yookassa
        self._payments = payment_repo
        self._orders = order_repo
        self._bot = bot
        self._on_order_paid = on_order_paid

    def set_order_paid_callback(
        self,
        callback: Callable[[int], Awaitable[None]],
    ) -> None:
        self._on_order_paid = callback

    @property
    def is_ready(self) -> bool:
        return self._yookassa.is_configured

    async def create_topup_payment(
        self,
        user_id: int,
        amount_rub: float,
        method: PaymentMethod,
    ) -> Payment:
        yk_res = await self._yookassa.create_payment(
            amount_rub=amount_rub,
            method=method,
            description=f"Пополнение баланса пользователя {user_id}",
            metadata={"user_id": str(user_id), "purpose": "topup"},
        )
        return await self._payments.create_payment(
            user_id=user_id,
            provider_payment_id=yk_res.provider_payment_id,
            method=method,
            amount_kopeks=rub_to_kopeks(amount_rub),
            purpose="topup",
            confirmation_url=yk_res.confirmation_url,
            sbp_qr_data=yk_res.sbp_qr_data,
        )

    async def create_order_payment(
        self,
        user_id: int,
        order_id: int,
        amount_rub: float,
        method: PaymentMethod,
        description: str,
    ) -> Payment:
        yk_res = await self._yookassa.create_payment(
            amount_rub=amount_rub,
            method=method,
            description=description,
            metadata={
                "user_id": str(user_id),
                "order_id": str(order_id),
                "purpose": "order",
            },
        )
        return await self._payments.create_payment(
            user_id=user_id,
            provider_payment_id=yk_res.provider_payment_id,
            method=method,
            amount_kopeks=rub_to_kopeks(amount_rub),
            purpose="order",
            order_id=order_id,
            confirmation_url=yk_res.confirmation_url,
            sbp_qr_data=yk_res.sbp_qr_data,
        )

    async def sync_payment(self, payment_id: int) -> PaymentSyncResult:
        payment = await self._payments.get_payment(payment_id)
        if payment is None:
            raise ValueError(f"Платёж {payment_id} не найден")

        if payment.status != "pending":
            return PaymentSyncResult(payment=payment, status=payment.status, newly_succeeded=False)

        remote_status = await self._yookassa.get_payment_status(payment.provider_payment_id)
        if remote_status == "succeeded":
            newly = await self._payments.mark_payment_succeeded_atomic(payment.id)
            updated = await self._payments.get_payment(payment.id)
            assert updated is not None
            if newly:
                await self._handle_newly_succeeded(updated)
            return PaymentSyncResult(payment=updated, status="succeeded", newly_succeeded=newly)

        if remote_status == "canceled":
            canceled = await self._payments.mark_payment_canceled(payment.id)
            if canceled and payment.purpose == "order" and payment.order_id is not None:
                await self._orders.update_order_status(
                    payment.order_id,
                    status="canceled",
                    error_message="Платёж отменён или истёк",
                )
            updated = await self._payments.get_payment(payment.id)
            assert updated is not None
            return PaymentSyncResult(payment=updated, status="canceled", newly_succeeded=False)

        return PaymentSyncResult(payment=payment, status=remote_status, newly_succeeded=False)

    async def _handle_newly_succeeded(self, payment: Payment) -> None:
        if payment.purpose == "topup":
            if self._bot is not None:
                try:
                    await self._bot.send_message(
                        payment.user_id,
                        f"✅ <b>Оплата прошла успешно!</b>\n"
                        f"На ваш баланс зачислено <b>{payment.amount_rub:.2f} ₽</b>.",
                        parse_mode="HTML",
                    )
                except Exception as exc:
                    logger.warning("Не удалось уведомить user_id=%s о пополнении: %s", payment.user_id, exc)
            return

        if payment.purpose == "order" and payment.order_id is not None:
            if self._on_order_paid is not None:
                await self._on_order_paid(payment.order_id)

    async def poll_pending_payments(self, ttl_minutes: int = 30) -> int:
        pending = await self._payments.list_pending_payments(ttl_minutes=ttl_minutes)
        processed = 0
        for payment in pending:
            try:
                res = await self.sync_payment(payment.id)
                if res.newly_succeeded:
                    processed += 1
            except Exception as exc:
                logger.warning("Ошибка поллинга платежа #%s: %s", payment.id, exc)
        return processed
