"""Тесты дизайна кнопок, стилей Bot API и карточек интерфейса."""

from database.repositories import CatalogPackage, SponsorChannel
from handlers.start import _main_menu_text
from keyboards.admin_kb import build_admin_menu_kb, build_yookassa_admin_kb
from keyboards.user_kb import (
    BTN_ADMIN,
    BTN_PROFILE,
    BTN_STARS,
    build_bottom_menu_kb,
    build_invoice_kb,
    build_main_menu_kb,
    build_payment_methods_kb,
    build_sponsor_keyboard,
    build_stars_packages_kb,
)


def test_bottom_reply_keyboard_styles_and_admin_button() -> None:
    user_kb = build_bottom_menu_kb(is_admin=False)
    user_texts = [btn.text for row in user_kb.keyboard for btn in row]
    assert BTN_STARS in user_texts
    assert BTN_PROFILE in user_texts
    assert BTN_ADMIN not in user_texts
    assert user_kb.keyboard[0][0].style == "primary"
    assert user_kb.keyboard[1][0].style == "success"

    admin_kb = build_bottom_menu_kb(is_admin=True)
    admin_texts = [btn.text for row in admin_kb.keyboard for btn in row]
    assert BTN_ADMIN in admin_texts


def test_inline_keyboards_semantic_styles() -> None:
    main_kb = build_main_menu_kb(is_admin=True)
    assert main_kb.inline_keyboard[0][0].style == "primary"
    assert main_kb.inline_keyboard[1][0].style == "success"

    sponsor_kb = build_sponsor_keyboard(
        [SponsorChannel(1, "@ch", "Канал", "https://t.me/ch", True, "")]
    )
    assert sponsor_kb.inline_keyboard[0][0].style == "primary"
    assert sponsor_kb.inline_keyboard[1][0].style == "success"

    pay_kb = build_payment_methods_kb("order_pay", include_balance=True, balance_rub=500.0)
    assert pay_kb.inline_keyboard[0][0].style == "success"
    assert pay_kb.inline_keyboard[1][0].style == "primary"
    assert pay_kb.inline_keyboard[2][0].style == "danger"

    inv_kb = build_invoice_kb(10, "https://yoomoney.ru/pay")
    assert inv_kb.inline_keyboard[0][0].style == "primary"
    assert inv_kb.inline_keyboard[1][0].style == "success"

    stars_kb = build_stars_packages_kb(
        [(CatalogPackage(1, "stars", "100 ⭐", 100, None, True, 10), 185.0)]
    )
    assert "100 ⭐" in stars_kb.inline_keyboard[0][0].text

    adm_kb = build_admin_menu_kb()
    assert adm_kb.inline_keyboard[1][0].style == "success"

    yk_kb = build_yookassa_admin_kb()
    assert yk_kb.inline_keyboard[0][0].style == "primary"
    assert yk_kb.inline_keyboard[1][1].style == "success"


def test_main_menu_text_escapes_html_and_has_blockquote() -> None:
    txt = _main_menu_text("<script>Alex</script>", 250.5)
    assert "&lt;script&gt;Alex&lt;/script&gt;" in txt
    assert "<blockquote>" in txt
    assert "250.50 ₽" in txt
