"""Тесты настройки Fragment + TON из админ-панели и проверки подключения."""

import httpx
import pytest

from keyboards.admin_kb import build_admin_menu_kb, build_fragment_admin_kb
from services.fragment import FragmentClient


async def test_fragment_runtime_credentials_and_check_connection() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if "hash=good_hash" in str(request.url) and "stel_token=valid" in request.headers.get("Cookie", ""):
            return httpx.Response(200, json={"found": {"recipient": "rec_durov"}})
        return httpx.Response(200, json={"error": "Invalid hash or session"})

    client = FragmentClient("", "", "", transport=httpx.MockTransport(handler))
    assert client.is_configured is False

    with pytest.raises(RuntimeError, match="не настроен"):
        await client.check_connection()

    client.update_credentials(
        fragment_hash="good_hash",
        fragment_cookies="stel_token=valid",
        ton_mnemonic="one two three",
    )
    with pytest.raises(RuntimeError, match="Неверная длина"):
        await client.check_connection()

    client.update_credentials(
        ton_mnemonic=" ".join(["word"] * 24),
        wallet_version="v5r1",
        ton_api_key="ton_key_123",
    )
    assert client.wallet_version == "v5r1"
    assert client.has_ton_api_key is True

    res = await client.check_connection()
    assert res["recipient"] == "rec_durov"
    assert res["wallet_version"] == "v5r1"
    assert res["words"] == "24"


def test_fragment_admin_keyboards() -> None:
    menu_kb = build_admin_menu_kb()
    callbacks = [btn.callback_data for row in menu_kb.inline_keyboard for btn in row]
    assert "admin:fragment" in callbacks

    frag_kb = build_fragment_admin_kb("v5r1")
    frag_callbacks = [btn.callback_data for row in frag_kb.inline_keyboard for btn in row]
    assert "admin:frag_set_keys" in frag_callbacks
    assert "admin:frag_toggle_wallet" in frag_callbacks
    assert "admin:frag_test" in frag_callbacks
    assert frag_kb.inline_keyboard[2][0].style == "success"
