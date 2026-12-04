"""Хэндлеры пополнения баланса и проверки платежей ЮKassa (СБП / Карта)."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from database.repositories import Payment
from keyboards.user_kb import (
    BTN_TOPUP,
    build_back_to_menu_kb,
    build_invoice_kb,
    build_payment_methods_kb,
    build_topup_amounts_kb,
)
from services.payment_processor import PaymentCoordinator
from services.yookassa import PaymentMethod, YooKassaError, make_qr_png

router = Router(name="payments")


class TopupStates(StatesGroup):
    waiting_amount = State()
    choosing_method = State()


async def send_payment_invoice(
    target_message: Message,
    payment: Payment,
    title: str,
) -> None:
    """Отправляет пользователю счёт ЮKassa (QR для СБП или ссылку для карты)."""
    kb = build_invoice_kb(payment.id, payment.confirmation_url)
    method_label = "СБП (ЮKassa)" if payment.method == "sbp" else "Банковская карта (ЮKassa)"
    caption = (
        f"🧾 <b>{title}</b>\n\n"
        f"<blockquote>Сумма: <b>{payment.amount_rub:.2f} ₽</b>\n"
        f"Способ: <b>{method_label}</b></blockquote>\n\n"
        "После оплаты нажмите <b>«🔄 Проверить оплату»</b> "
        "(бот также проверяет статус автоматически)."
    )

    if payment.method == "sbp" and payment.sbp_qr_data:
        qr_bytes = make_qr_png(payment.sbp_qr_data)
        await target_message.answer_photo(
            photo=BufferedInputFile(qr_bytes, filename=f"sbp_{payment.id}.png"),
            caption=caption,
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    await target_message.answer(caption, reply_markup=kb, parse_mode="HTML")


@router.message(F.text == BTN_TOPUP)
async def msg_topup_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "💳 <b>Пополнение баланса</b>\n\n"
        "<blockquote>Оплата через <b>ЮKassa</b> (СБП по QR или банковская карта).</blockquote>\n\n"
        "Выберите сумму или введите свою:",
        reply_markup=build_topup_amounts_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "topup:start")
async def cb_topup_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.edit_text(
            "💳 <b>Пополнение баланса</b>\n\nВыберите сумму или введите свою:",
            reply_markup=build_topup_amounts_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "topup:custom")
async def cb_topup_custom(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(TopupStates.waiting_amount)
    if callback.message:
        await callback.message.edit_text(
            "✏️ Введите сумму пополнения в рублях (от 10 до 100 000 ₽):",
            reply_markup=build_back_to_menu_kb(),
        )
    await callback.answer()


@router.message(TopupStates.waiting_amount)
async def msg_topup_amount(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").replace(",", ".").strip()
    try:
        amount = round(float(raw), 2)
    except ValueError:
        await message.answer("Введите корректное число, например: `350`", parse_mode="Markdown")
        return

    if amount < 10 or amount > 100_000:
        await message.answer("Сумма должна быть от 10 до 100 000 ₽.")
        return

    await state.update_data(topup_amount=amount)
    await state.set_state(TopupStates.choosing_method)
    await message.answer(
        f"Сумма пополнения: <b>{amount:.2f} ₽</b>\nВыберите способ оплаты:",
        reply_markup=build_payment_methods_kb("topup_pay", include_balance=False),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("topup:amount:"))
async def cb_topup_fixed_amount(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None
    amount = float(callback.data.split(":")[-1])
    await state.update_data(topup_amount=amount)
    await state.set_state(TopupStates.choosing_method)
    if callback.message:
        await callback.message.edit_text(
            f"Сумма пополнения: <b>{amount:.2f} ₽</b>\nВыберите способ оплаты:",
            reply_markup=build_payment_methods_kb("topup_pay", include_balance=False),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("topup_pay:"))
async def cb_topup_create_invoice(
    callback: CallbackQuery,
    state: FSMContext,
    payment_coordinator: PaymentCoordinator,
) -> None:
    assert callback.data is not None
    method_raw = callback.data.split(":")[-1]
    if method_raw not in ("sbp", "bank_card"):
        await callback.answer("Неизвестный способ оплаты", show_alert=True)
        return

    data = await state.get_data()
    amount = float(data.get("topup_amount", 0))
    if amount <= 0:
        await callback.answer("Сессия истекла, выберите сумму заново.", show_alert=True)
        await state.clear()
        return

    method: PaymentMethod = method_raw  # type: ignore[assignment]
    try:
        payment = await payment_coordinator.create_topup_payment(
            user_id=callback.from_user.id,
            amount_rub=amount,
            method=method,
        )
    except YooKassaError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await state.clear()
    await callback.answer()
    if callback.message:
        await send_payment_invoice(callback.message, payment, "Счёт на пополнение баланса")


@router.callback_query(F.data.startswith("pay:check:"))
async def cb_check_payment(
    callback: CallbackQuery,
    payment_coordinator: PaymentCoordinator,
) -> None:
    assert callback.data is not None
    payment_id = int(callback.data.split(":")[-1])
    try:
        result = await payment_coordinator.sync_payment(payment_id)
    except YooKassaError as exc:
        await callback.answer(f"Ошибка проверки: {exc}", show_alert=True)
        return
    except ValueError:
        await callback.answer("Платёж не найден.", show_alert=True)
        return

    if result.status == "succeeded":
        await callback.answer("✅ Оплата подтверждена!", show_alert=True)
        return
    if result.status == "canceled":
        await callback.answer("❌ Платёж отменён или истёк.", show_alert=True)
        return

    await callback.answer("⏳ Платёж ещё не оплачен. Попробуйте через пару секунд.", show_alert=True)
