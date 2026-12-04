"""Хэндлеры каталога товаров: покупка TG Stars и TG Premium."""

from __future__ import annotations

import re
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from database.repositories import UserRepo
from handlers.payments import send_payment_invoice
from keyboards.user_kb import (
    BTN_PREMIUM,
    BTN_STARS,
    build_back_to_menu_kb,
    build_payment_methods_kb,
    build_premium_packages_kb,
    build_recipient_kb,
    build_stars_packages_kb,
)
from services.orders import (
    InsufficientBalanceError,
    InvalidOrderParamsError,
    OrderService,
)
from services.yookassa import PaymentMethod, YooKassaError

router = Router(name="catalog")

USERNAME_RE = re.compile(r"^@?[a-zA-Z0-9_]{5,32}$")


class CatalogStates(StatesGroup):
    waiting_custom_stars = State()
    waiting_recipient = State()
    choosing_payment = State()


def _normalize_username(raw: str) -> str | None:
    cleaned = raw.strip()
    if not USERNAME_RE.match(cleaned):
        return None
    return "@" + cleaned.lstrip("@")


async def _ask_recipient(
    target: Message,
    state: FSMContext,
    product_label: str,
    amount_rub: float,
    own_username: str | None,
    edit: bool = False,
) -> None:
    await state.set_state(CatalogStates.waiting_recipient)
    text = (
        f"🛒 <b>{product_label}</b>\n"
        f"Стоимость: <b>{amount_rub:.2f} ₽</b>\n\n"
        "Введите <code>@username</code> получателя (например <code>@durov</code>)"
    )
    if own_username:
        text += " или нажмите кнопку ниже:"
    else:
        text += ":"
    kb = build_recipient_kb(own_username)
    if edit:
        await target.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


async def _show_checkout(
    target: Message,
    state: FSMContext,
    user_repo: UserRepo,
    user_id: int,
    edit: bool = False,
) -> None:
    data = await state.get_data()
    product_type = data["product_type"]
    quantity = int(data["quantity"])
    amount_rub = float(data["amount_rub"])
    recipient = str(data["recipient"])

    user = await user_repo.get_user(user_id)
    balance = user.balance_rub if user else 0.0
    title = f"{quantity} ⭐ TG Stars" if product_type == "stars" else f"TG Premium ({quantity} мес.)"

    await state.set_state(CatalogStates.choosing_payment)
    text = (
        "🧾 <b>Подтверждение заказа</b>\n\n"
        f"<blockquote>Товар: <b>{title}</b>\n"
        f"Получатель: <code>{recipient}</code>\n"
        f"К оплате: <b>{amount_rub:.2f} ₽</b>\n"
        f"Ваш баланс: <b>{balance:.2f} ₽</b></blockquote>\n\n"
        "Выберите способ оплаты:"
    )
    kb = build_payment_methods_kb("order_pay", include_balance=True, balance_rub=balance)
    if edit:
        await target.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(F.text == BTN_STARS)
async def msg_buy_stars(
    message: Message,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    await state.clear()
    min_s, max_s, price = await order_service.get_stars_limits()
    packages = await order_service.list_active_stars_packages()
    text = (
        "⭐ <b>Покупка Telegram Stars</b>\n\n"
        f"<blockquote>Курс: <b>{price:.2f} ₽ / 1 ⭐</b>\n"
        f"Лимит: от <b>{min_s}</b> до <b>{max_s}</b> ⭐</blockquote>\n\n"
        "Выберите пакет или укажите своё количество:"
    )
    await message.answer(text, reply_markup=build_stars_packages_kb(packages), parse_mode="HTML")


@router.callback_query(F.data == "buy:stars")
async def cb_buy_stars(
    callback: CallbackQuery,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    await state.clear()
    min_s, max_s, price = await order_service.get_stars_limits()
    packages = await order_service.list_active_stars_packages()
    text = (
        "⭐ <b>Покупка Telegram Stars</b>\n\n"
        f"Текущий курс: <b>{price:.2f} ₽ / 1 ⭐</b>\n"
        f"Доступно от <b>{min_s}</b> до <b>{max_s}</b> ⭐.\n\n"
        "Выберите пакет или укажите своё количество:"
    )
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=build_stars_packages_kb(packages),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("stars:qty:"))
async def cb_stars_fixed_qty(
    callback: CallbackQuery,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    assert callback.data is not None
    qty = int(callback.data.split(":")[-1])
    try:
        price = await order_service.calculate_stars_price(qty)
    except InvalidOrderParamsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await state.update_data(product_type="stars", quantity=qty, amount_rub=price)
    await callback.answer()
    if callback.message:
        await _ask_recipient(
            callback.message,
            state,
            f"{qty} ⭐ Telegram Stars",
            price,
            callback.from_user.username,
            edit=True,
        )


@router.callback_query(F.data == "stars:custom")
async def cb_stars_custom(
    callback: CallbackQuery,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    min_s, max_s, _ = await order_service.get_stars_limits()
    await state.set_state(CatalogStates.waiting_custom_stars)
    if callback.message:
        await callback.message.edit_text(
            f"✏️ Введите нужное количество Stars (от {min_s} до {max_s}):",
            reply_markup=build_back_to_menu_kb(),
        )
    await callback.answer()


@router.message(CatalogStates.waiting_custom_stars)
async def msg_stars_custom_qty(
    message: Message,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    assert message.from_user is not None
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Введите целое число, например: `150`", parse_mode="Markdown")
        return

    qty = int(raw)
    try:
        price = await order_service.calculate_stars_price(qty)
    except InvalidOrderParamsError as exc:
        await message.answer(str(exc))
        return

    await state.update_data(product_type="stars", quantity=qty, amount_rub=price)
    await _ask_recipient(
        message,
        state,
        f"{qty} ⭐ Telegram Stars",
        price,
        message.from_user.username,
        edit=False,
    )


@router.message(F.text == BTN_PREMIUM)
async def msg_buy_premium(
    message: Message,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    await state.clear()
    packages = await order_service.list_active_premium_packages()
    await message.answer(
        "👑 <b>Покупка Telegram Premium</b>\n\n"
        "<blockquote>Оформление подарком на любой аккаунт по <code>@username</code>.</blockquote>\n\n"
        "Выберите срок подписки:",
        reply_markup=build_premium_packages_kb(packages),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "buy:premium")
async def cb_buy_premium(
    callback: CallbackQuery,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    await state.clear()
    packages = await order_service.list_active_premium_packages()
    if callback.message:
        await callback.message.edit_text(
            "👑 <b>Покупка Telegram Premium</b>\n\n"
            "Оформление подарком на любой аккаунт по <code>@username</code>.\n"
            "Выберите срок подписки:",
            reply_markup=build_premium_packages_kb(packages),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("premium:months:"))
async def cb_premium_months(
    callback: CallbackQuery,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    assert callback.data is not None
    months = int(callback.data.split(":")[-1])
    try:
        price = await order_service.calculate_premium_price(months)
    except InvalidOrderParamsError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await state.update_data(product_type="premium", quantity=months, amount_rub=price)
    await callback.answer()
    if callback.message:
        await _ask_recipient(
            callback.message,
            state,
            f"Telegram Premium ({months} мес.)",
            price,
            callback.from_user.username,
            edit=True,
        )


@router.callback_query(F.data == "catalog:self_recipient")
async def cb_self_recipient(
    callback: CallbackQuery,
    state: FSMContext,
    user_repo: UserRepo,
) -> None:
    if not callback.from_user.username:
        await callback.answer("У вас не установлен @username в Telegram!", show_alert=True)
        return
    await state.update_data(recipient=f"@{callback.from_user.username}")
    await callback.answer()
    if callback.message:
        await _show_checkout(
            callback.message,
            state,
            user_repo,
            callback.from_user.id,
            edit=True,
        )


@router.message(CatalogStates.waiting_recipient)
async def msg_recipient(
    message: Message,
    state: FSMContext,
    user_repo: UserRepo,
) -> None:
    assert message.from_user is not None
    normalized = _normalize_username(message.text or "")
    if normalized is None:
        await message.answer(
            "Некорректный @username. Пример: <code>@durov</code> (от 5 до 32 символов).",
            parse_mode="HTML",
        )
        return

    await state.update_data(recipient=normalized)
    await _show_checkout(
        message,
        state,
        user_repo,
        message.from_user.id,
        edit=False,
    )


@router.callback_query(F.data.startswith("order_pay:"))
async def cb_order_pay(
    callback: CallbackQuery,
    state: FSMContext,
    order_service: OrderService,
) -> None:
    assert callback.data is not None
    method = callback.data.split(":")[-1]
    data = await state.get_data()
    if "product_type" not in data or "recipient" not in data:
        await callback.answer("Сессия заказа истекла, начните заново.", show_alert=True)
        await state.clear()
        return

    product_type = str(data["product_type"])
    quantity = int(data["quantity"])
    recipient = str(data["recipient"])

    if method == "balance":
        try:
            order = await order_service.purchase_with_balance(
                user_id=callback.from_user.id,
                product_type=product_type,
                quantity=quantity,
                target_username=recipient,
            )
        except InsufficientBalanceError:
            await callback.answer(
                "Недостаточно средств на балансе! Пополните баланс или оплатите по СБП / Картой.",
                show_alert=True,
            )
            return
        except InvalidOrderParamsError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

        await state.clear()
        await callback.answer(f"Заказ #{order.id} оформлен!")
        if callback.message:
            await callback.message.edit_text(
                f"📦 <b>Заказ #{order.id} принят в работу!</b>\n"
                f"Статус: <code>{order.status}</code>",
                reply_markup=build_back_to_menu_kb(),
                parse_mode="HTML",
            )
        return

    if method not in ("sbp", "bank_card"):
        await callback.answer("Неизвестный способ оплаты", show_alert=True)
        return

    yk_method: PaymentMethod = method  # type: ignore[assignment]
    try:
        order, payment = await order_service.create_yookassa_order(
            user_id=callback.from_user.id,
            product_type=product_type,
            quantity=quantity,
            target_username=recipient,
            method=yk_method,
        )
    except (YooKassaError, InvalidOrderParamsError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await state.clear()
    await callback.answer()
    if callback.message:
        await send_payment_invoice(callback.message, payment, f"Оплата заказа #{order.id}")
