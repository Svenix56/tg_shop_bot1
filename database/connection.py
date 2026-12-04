"""Подключение и миграции SQLite (aiosqlite)."""

from __future__ import annotations

from pathlib import Path
import aiosqlite


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT NOT NULL DEFAULT '',
    balance_kopeks INTEGER NOT NULL DEFAULT 0,
    is_banned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sponsor_channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    invite_url TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    product_type TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    target_username TEXT NOT NULL,
    amount_kopeks INTEGER NOT NULL,
    payment_source TEXT NOT NULL,
    status TEXT NOT NULL,
    external_tx_id TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    provider TEXT NOT NULL DEFAULT 'yookassa',
    provider_payment_id TEXT NOT NULL UNIQUE,
    method TEXT NOT NULL,
    amount_kopeks INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    purpose TEXT NOT NULL,
    order_id INTEGER,
    confirmation_url TEXT,
    sbp_qr_data TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (user_id),
    FOREIGN KEY (order_id) REFERENCES orders (id)
);

CREATE TABLE IF NOT EXISTS catalog_packages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_type TEXT NOT NULL,
    title TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price_kopeks INTEGER,
    is_active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    UNIQUE(product_type, quantity)
);

CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders (user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (status);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments (status);
CREATE INDEX IF NOT EXISTS idx_payments_user_id ON payments (user_id);
CREATE INDEX IF NOT EXISTS idx_packages_type ON catalog_packages (product_type, is_active);
"""


DEFAULT_PACKAGES = (
    ("stars", "50 ⭐", 50, None, 10),
    ("stars", "100 ⭐", 100, None, 20),
    ("stars", "250 ⭐", 250, None, 30),
    ("stars", "500 ⭐", 500, None, 40),
    ("stars", "1000 ⭐", 1000, None, 50),
)


class Database:
    """Управляет жизненным циклом подключения SQLite и инициализацией схемы."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных не инициализирована. Вызовите connect().")
        return self._conn

    async def connect(self, default_settings: dict[str, str] | None = None) -> None:
        """Открывает соединение, применяет PRAGMA, создаёт таблицы и сидирует настройки."""
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(str(self.db_path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON;")
        await self._conn.execute("PRAGMA journal_mode = WAL;")
        await self._conn.executescript(SCHEMA_SQL)

        if default_settings:
            for key, value in default_settings.items():
                await self._conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?);",
                    (key, value),
                )

        async with self._conn.execute("SELECT COUNT(*) AS cnt FROM catalog_packages;") as cur:
            row = await cur.fetchone()
        if row and int(row["cnt"]) == 0:
            for p_type, title, qty, price_k, order_idx in DEFAULT_PACKAGES:
                await self._conn.execute(
                    """
                    INSERT OR IGNORE INTO catalog_packages (product_type, title, quantity, price_kopeks, sort_order)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (p_type, title, qty, price_k, order_idx),
                )
            prem_defaults = (
                (3, "3 мес.", float((default_settings or {}).get("premium_3m_rub", "1290.0")), 10),
                (6, "6 мес.", float((default_settings or {}).get("premium_6m_rub", "1890.0")), 20),
                (12, "12 мес.", float((default_settings or {}).get("premium_12m_rub", "3290.0")), 30),
            )
            for months, title, rub_price, order_idx in prem_defaults:
                await self._conn.execute(
                    """
                    INSERT OR IGNORE INTO catalog_packages (product_type, title, quantity, price_kopeks, sort_order)
                    VALUES ('premium', ?, ?, ?, ?);
                    """,
                    (title, months, int(round(rub_price * 100)), order_idx),
                )

        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
