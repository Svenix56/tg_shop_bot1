"""Тесты загрузки конфигурации."""

from pathlib import Path
import pytest

from config import load_settings


def test_load_settings_from_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("ADMIN_IDS", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BOT_TOKEN=123:ABC\n"
        "ADMIN_IDS=111, 222\n"
        "YOOKASSA_SHOP_ID=shop1\n"
        "YOOKASSA_SECRET_KEY=secret1\n",
        encoding="utf-8",
    )

    settings = load_settings(env_file)
    assert settings.bot_token == "123:ABC"
    assert settings.admin_ids == (111, 222)
    assert settings.yookassa_configured is True
    assert settings.fragment_configured is False
    assert settings.default_prices["star_price_rub"] == "1.85"


def test_load_settings_requires_bot_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("ADMIN_IDS=1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="BOT_TOKEN"):
        load_settings(env_file)
