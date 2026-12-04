"""Сервис расчёта цен, оформления и выдачи заказов (Stars / Premium)."""

from __future__ import annotations

import logging
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.repositories import (
    CatalogPackage,
    Order,
    OrderRepo,
    PackageRepo,
    Payment,
    SettingsRepo,
    UserRepo,
    rub_to_kopeks,
)
from services.fragment import FragmentClient
from services.payment_processor import PaymentCoordinator
from services.yookassa import PaymentMethod

logger = logging.getLogger(__name__)


class InsufficientBalanceError(RuntimeError):
    """Недостаточно средств на внутреннем балансе."""


class InvalidOrderParamsError(ValueError):
    """Неверные параметры заказа."""


def build_manual_order_admin_kb(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ Выдано",
            callback_data=f"admin:order_done:{order_id}",
            style="success",
        ),
        InlineKeyboardButton(
            text="↩️ Отмена + возврат",
            callback_data=f"admin:order_refund:{order_id}",
            style="danger",
        ),
    )
    return builder.as_markup()


def format_order_title(order: Order) -> str:
    if order.product_type == "stars":
        return f"{order.quantity} ⭐ Telegram Stars"
    return f"Telegram Premium ({order.quantity} мес.)"


class OrderService:
    """Управляет оформлением, оплатой и выдачей заказов."""

    def __init__(
        self,
        order_repo: OrderRepo,
        user_repo: UserRepo,
        settings_repo: SettingsRepo,
        fragment: FragmentClient,
        payment_coordinator: PaymentCoordinator,
        admin_ids: tuple[int, ...],
        bot: Bot | None = None,
        package_repo: PackageRepo | None = None,
    ) -> None:
        self._orders = order_repo
        self._users = user_repo
        self._settings = settings_repo
        self._fragment = fragment
        self._payments = payment_coordinator
        self._admin_ids = admin_ids
        self._bot = bot
        self._packages = package_repo

    async def get_stars_limits(self) -> tuple[int, int, float]:
        min_stars = await self._settings.get_int("min_stars", 50)
        max_stars = await self._settings.get_int("max_stars", 10000)
        price_per_star = await self._settings.get_float("star_price_rub", 1.85)
        return min_stars, max_stars, price_per_star

    async def list_active_stars_packages(self) -> list[tuple[CatalogPackage, float]]:
        if self._packages is None:
            return []
        _, _, price_per_star = await self.get_stars_limits()
        packages = await self._packages.list_packages("stars", only_active=True)
        result: list[tuple[CatalogPackage, float]] = []
        for pkg in packages:
            rub = pkg.price_rub if pkg.price_rub is not None else round(pkg.quantity * price_per_star, 2)
            result.append((pkg, rub))
        return result

    async def list_active_premium_packages(self) -> list[tuple[CatalogPackage, float]]:
        if self._packages is None:
            return []
        packages = await self._packages.list_packages("premium", only_active=True)
        result: list[tuple[CatalogPackage, float]] = []
        for pkg in packages:
            if pkg.price_rub is not None:
                rub = pkg.price_rub
            else:
                rub = await self._settings.get_float(f"premium_{pkg.quantity}m_rub", 1290.0)
            result.append((pkg, rub))
        return result

    async def calculate_stars_price(self, quantity: int) -> float:
        if self._packages is not None:
            pkg = await self._packages.get_by_type_and_qty("stars", quantity)
            if pkg is not None and pkg.is_active and pkg.price_rub is not None:
                return round(pkg.price_rub, 2)
        min_stars, max_stars, price_per_star = await self.get_stars_limits()
        if quantity < min_stars or quantity > max_stars:
            raise InvalidOrderParamsError(
                f"Количество звёзд должно быть от {min_stars} до {max_stars}."
            )
        return round(quantity * price_per_star, 2)

    async def get_premium_prices(self) -> dict[int, float]:
        if self._packages is not None:
            active = await self.list_active_premium_packages()
            if active:
                return {pkg.quantity: rub for pkg, rub in active}
        return {
            3: await self._settings.get_float("premium_3m_rub", 1290.0),
            6: await self._settings.get_float("premium_6m_rub", 1890.0),
            12: await self._settings.get_float("premium_12m_rub", 3290.0),
        }

    async def calculate_premium_price(self, months: int) -> float:
        prices = await self.get_premium_prices()
        if months not in prices:
            raise InvalidOrderParamsError("Выбранный тариф Telegram Premium недоступен.")
        return round(prices[months], 2)

    async def calculate_price(self, product_type: str, quantity: int) -> float:
        if product_type == "stars":
            return await self.calculate_stars_price(quantity)
        if product_type == "premium":
            return await self.calculate_premium_price(quantity)
        raise InvalidOrderParamsError(f"Неизвестный тип товара: {product_type}")

    async def purchase_with_balance(
        self,
        user_id: int,
        product_type: str,
        quantity: int,
        target_username: str,
    ) -> Order:
        amount_rub = await self.calculate_price(product_type, quantity)
        amount_kopeks = rub_to_kopeks(amount_rub)

        ok = await self._users.deduct_balance(user_id, amount_kopeks)
        if not ok:
            raise InsufficientBalanceError("На балансе недостаточно средств.")

        order = await self._orders.create_order(
            user_id=user_id,
            product_type=product_type,
            quantity=quantity,
            target_username=target_username,
            amount_kopeks=amount_kopeks,
            payment_source="balance",
            status="paid",
        )
        return await self.fulfill_order(order.id)

    async def create_yookassa_order(
        self,
        user_id: int,
        product_type: str,
        quantity: int,
        target_username: str,
        method: PaymentMethod,
    ) -> tuple[Order, Payment]:
        amount_rub = await self.calculate_price(product_type, quantity)
        amount_kopeks = rub_to_kopeks(amount_rub)

        order = await self._orders.create_order(
            user_id=user_id,
            product_type=product_type,
            quantity=quantity,
            target_username=target_username,
            amount_kopeks=amount_kopeks,
            payment_source=f"yookassa_{method}",
            status="awaiting_payment",
        )
        title = format_order_title(order)
        try:
            payment = await self._payments.create_order_payment(
                user_id=user_id,
                order_id=order.id,
                amount_rub=amount_rub,
                method=method,
                description=f"Заказ #{order.id}: {title} для {target_username}",
            )
        except Exception as exc:
            await self._orders.update_order_status(
                order.id,
                status="canceled",
                error_message=str(exc),
            )
            raise

        return order, payment

    async def fulfill_order(self, order_id: int) -> Order:
        order = await self._orders.get_order(order_id)
        if order is None:
            raise ValueError(f"Заказ #{order_id} не найден")
        if order.status in ("completed", "manual_pending", "canceled", "refunded"):
            return order

        await self._orders.update_order_status(order.id, status="processing")
        if order.product_type == "stars":
            res = await self._fragment.deliver_stars(order.target_username, order.quantity)
        else:
            res = await self._fragment.deliver_premium(order.target_username, order.quantity)

        if res.success:
            updated = await self._orders.update_order_status(
                order.id,
                status="completed",
                external_tx_id=res.tx_id,
                error_message=None,
            )
            assert updated is not None
            await self._notify_user(
                order.user_id,
                f"✅ <b>Заказ #{order.id} выполнен!</b>\n"
                f"Товар: <b>{format_order_title(order)}</b>\n"
                f"Получатель: <code>{order.target_username}</code>\n"
                f"ID транзакции: <code>{res.tx_id or 'ok'}</code>",
            )
            return updated

        updated = await self._orders.update_order_status(
            order.id,
            status="manual_pending",
            error_message=res.error,
        )
        assert updated is not None
        await self._notify_user(
            order.user_id,
            f"⏳ <b>Заказ #{order.id} оплачен!</b>\n"
            f"Товар: <b>{format_order_title(order)}</b> для <code>{order.target_username}</code>.\n"
            "Автовыдача временно недоступна — заявка передана менеджеру, ожидайте выдачи.",
        )
        await self._notify_admins_manual_order(updated)
        return updated

    async def _notify_user(self, user_id: int, text: str) -> None:
        if self._bot is None:
            return
        try:
            await self._bot.send_message(user_id, text, parse_mode="HTML")
        except Exception as exc:
            logger.warning("Не удалось уведомить user_id=%s: %s", user_id, exc)

    async def _notify_admins_manual_order(self, order: Order) -> None:
        if self._bot is None:
            return
        text = (
            f"🔔 <b>Новый заказ на ручную выдачу #{order.id}</b>\n\n"
            f"Покупатель: <code>{order.user_id}</code>\n"
            f"Товар: <b>{format_order_title(order)}</b>\n"
            f"Получатель: <code>{order.target_username}</code>\n"
            f"Сумма: <b>{order.amount_rub:.2f} ₽</b>\n"
            f"Причина fallback: <i>{order.error_message or 'не указана'}</i>"
        )
        kb = build_manual_order_admin_kb(order.id)
        for admin_id in self._admin_ids:
            try:
                await self._bot.send_message(admin_id, text, reply_markup=kb, parse_mode="HTML")
            except Exception as exc:
                logger.warning("Не удалось уведомить админа %s: %s", admin_id, exc)
