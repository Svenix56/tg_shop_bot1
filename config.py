"""Конфигурация бота, загружаемая из переменных окружения (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv


def _parse_int_list(raw: str) -> tuple[int, ...]:
    items: list[int] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        items.append(int(cleaned))
    return tuple(items)


@dataclass(frozen=True)
class Settings:
    """Настройки приложения tg_shop_bot."""

    bot_token: str
    admin_ids: tuple[int, ...]
    db_path: Path

    yookassa_shop_id: str
    yookassa_secret_key: str
    yookassa_return_url: str
    payment_poll_interval: int
    payment_ttl_minutes: int

    fragment_hash: str
    fragment_cookies: str
    ton_mnemonic: str
    ton_api_key: str
    ton_wallet_version: str

    default_star_price_rub: float
    default_min_stars: int
    default_max_stars: int
    default_premium_3m_rub: float
    default_premium_6m_rub: float
    default_premium_12m_rub: float

    log_level: str = "INFO"
    default_prices: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "default_prices",
            {
                "star_price_rub": f"{self.default_star_price_rub:.2f}",
                "min_stars": str(self.default_min_stars),
                "max_stars": str(self.default_max_stars),
                "premium_3m_rub": f"{self.default_premium_3m_rub:.2f}",
                "premium_6m_rub": f"{self.default_premium_6m_rub:.2f}",
                "premium_12m_rub": f"{self.default_premium_12m_rub:.2f}",
            },
        )

    @property
    def yookassa_configured(self) -> bool:
        return bool(self.yookassa_shop_id and self.yookassa_secret_key)

    @property
    def fragment_configured(self) -> bool:
        return bool(self.fragment_hash and self.fragment_cookies and self.ton_mnemonic)


def load_settings(env_file: str | Path | None = None) -> Settings:
    """Загружает настройки из .env (если указан или существует) и окружения."""
    if env_file is not None:
        load_dotenv(env_file, override=True)
    else:
        load_dotenv(override=False)

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise ValueError("BOT_TOKEN не задан в окружении или .env")

    return Settings(
        bot_token=bot_token,
        admin_ids=_parse_int_list(os.getenv("ADMIN_IDS", "")),
        db_path=Path(os.getenv("DB_PATH", "data/shop.db")),
        yookassa_shop_id=os.getenv("YOOKASSA_SHOP_ID", "").strip(),
        yookassa_secret_key=os.getenv("YOOKASSA_SECRET_KEY", "").strip(),
        yookassa_return_url=os.getenv("YOOKASSA_RETURN_URL", "https://t.me").strip(),
        payment_poll_interval=max(3, int(os.getenv("PAYMENT_POLL_INTERVAL", "10"))),
        payment_ttl_minutes=max(5, int(os.getenv("PAYMENT_TTL_MINUTES", "30"))),
        fragment_hash=os.getenv("FRAGMENT_HASH", "").strip(),
        fragment_cookies=os.getenv("FRAGMENT_COOKIES", "").strip(),
        ton_mnemonic=os.getenv("TON_MNEMONIC", "").strip(),
        ton_api_key=os.getenv("TON_API_KEY", "").strip(),
        ton_wallet_version=os.getenv("TON_WALLET_VERSION", "v4r2").strip().lower(),
        default_star_price_rub=float(os.getenv("DEFAULT_STAR_PRICE_RUB", "1.85")),
        default_min_stars=int(os.getenv("DEFAULT_MIN_STARS", "50")),
        default_max_stars=int(os.getenv("DEFAULT_MAX_STARS", "10000")),
        default_premium_3m_rub=float(os.getenv("DEFAULT_PREMIUM_3M_RUB", "1290.0")),
        default_premium_6m_rub=float(os.getenv("DEFAULT_PREMIUM_6M_RUB", "1890.0")),
        default_premium_12m_rub=float(os.getenv("DEFAULT_PREMIUM_12M_RUB", "3290.0")),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
    )
