"""Репозитории и доменные модели базы данных."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
import aiosqlite


def rub_to_kopeks(amount_rub: float | Decimal | int) -> int:
    """Переводит рубли в целые копейки без погрешности float."""
    dec = Decimal(str(amount_rub)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(dec * 100)


def kopeks_to_rub(kopeks: int) -> float:
    """Переводит копейки в рубли (2 знака после запятой)."""
    return round(kopeks / 100, 2)


@dataclass(frozen=True)
class User:
    user_id: int
    username: str | None
    full_name: str
    balance_kopeks: int
    is_banned: bool
    created_at: str

    @property
    def balance_rub(self) -> float:
        return kopeks_to_rub(self.balance_kopeks)

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> User:
        return cls(
            user_id=row["user_id"],
            username=row["username"],
            full_name=row["full_name"],
            balance_kopeks=row["balance_kopeks"],
            is_banned=bool(row["is_banned"]),
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class SponsorChannel:
    id: int
    chat_id: str
    title: str
    invite_url: str
    is_active: bool
    created_at: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> SponsorChannel:
        return cls(
            id=row["id"],
            chat_id=row["chat_id"],
            title=row["title"],
            invite_url=row["invite_url"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class Order:
    id: int
    user_id: int
    product_type: str
    quantity: int
    target_username: str
    amount_kopeks: int
    payment_source: str
    status: str
    external_tx_id: str | None
    error_message: str | None
    created_at: str
    updated_at: str

    @property
    def amount_rub(self) -> float:
        return kopeks_to_rub(self.amount_kopeks)

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> Order:
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            product_type=row["product_type"],
            quantity=row["quantity"],
            target_username=row["target_username"],
            amount_kopeks=row["amount_kopeks"],
            payment_source=row["payment_source"],
            status=row["status"],
            external_tx_id=row["external_tx_id"],
            error_message=row["error_message"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class Payment:
    id: int
    user_id: int
    provider: str
    provider_payment_id: str
    method: str
    amount_kopeks: int
    status: str
    purpose: str
    order_id: int | None
    confirmation_url: str | None
    sbp_qr_data: str | None
    created_at: str
    updated_at: str

    @property
    def amount_rub(self) -> float:
        return kopeks_to_rub(self.amount_kopeks)

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> Payment:
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            provider=row["provider"],
            provider_payment_id=row["provider_payment_id"],
            method=row["method"],
            amount_kopeks=row["amount_kopeks"],
            status=row["status"],
            purpose=row["purpose"],
            order_id=row["order_id"],
            confirmation_url=row["confirmation_url"],
            sbp_qr_data=row["sbp_qr_data"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class CatalogPackage:
    id: int
    product_type: str
    title: str
    quantity: int
    price_kopeks: int | None
    is_active: bool
    sort_order: int

    @property
    def price_rub(self) -> float | None:
        return kopeks_to_rub(self.price_kopeks) if self.price_kopeks is not None else None

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> CatalogPackage:
        return cls(
            id=row["id"],
            product_type=row["product_type"],
            title=row["title"],
            quantity=row["quantity"],
            price_kopeks=row["price_kopeks"],
            is_active=bool(row["is_active"]),
            sort_order=row["sort_order"],
        )


class UserRepo:
    """Операции с пользователями и балансом."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def upsert_user(
        self,
        user_id: int,
        username: str | None,
        full_name: str,
    ) -> User:
        await self._conn.execute(
            """
            INSERT INTO users (user_id, username, full_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name;
            """,
            (user_id, username, full_name),
        )
        await self._conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    async def get_user(self, user_id: int) -> User | None:
        async with self._conn.execute(
            "SELECT * FROM users WHERE user_id = ?;",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return User.from_row(row) if row else None

    async def add_balance(self, user_id: int, amount_kopeks: int) -> None:
        if amount_kopeks <= 0:
            raise ValueError("Сумма пополнения должна быть положительной")
        await self._conn.execute(
            "UPDATE users SET balance_kopeks = balance_kopeks + ? WHERE user_id = ?;",
            (amount_kopeks, user_id),
        )
        await self._conn.commit()

    async def deduct_balance(self, user_id: int, amount_kopeks: int) -> bool:
        """Атомарно списывает сумму с баланса, если средств достаточно."""
        if amount_kopeks <= 0:
            raise ValueError("Сумма списания должна быть положительной")
        cur = await self._conn.execute(
            """
            UPDATE users
            SET balance_kopeks = balance_kopeks - ?
            WHERE user_id = ? AND balance_kopeks >= ?;
            """,
            (amount_kopeks, user_id, amount_kopeks),
        )
        await self._conn.commit()
        return cur.rowcount > 0

    async def count_users(self) -> int:
        async with self._conn.execute("SELECT COUNT(*) AS cnt FROM users;") as cur:
            row = await cur.fetchone()
        return int(row["cnt"]) if row else 0

    async def list_user_ids(self) -> list[int]:
        async with self._conn.execute(
            "SELECT user_id FROM users WHERE is_banned = 0;"
        ) as cur:
            rows = await cur.fetchall()
        return [int(r["user_id"]) for r in rows]


class SettingsRepo:
    """Хранилище динамических настроек цен и лимитов."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get(self, key: str, default: str | None = None) -> str | None:
        async with self._conn.execute(
            "SELECT value FROM settings WHERE key = ?;",
            (key,),
        ) as cur:
            row = await cur.fetchone()
        return str(row["value"]) if row else default

    async def get_float(self, key: str, default: float = 0.0) -> float:
        raw = await self.get(key)
        return float(raw) if raw is not None else default

    async def get_int(self, key: str, default: int = 0) -> int:
        raw = await self.get(key)
        return int(float(raw)) if raw is not None else default

    async def set(self, key: str, value: str) -> None:
        await self._conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value;
            """,
            (key, str(value)),
        )
        await self._conn.commit()

    async def get_all(self) -> dict[str, str]:
        async with self._conn.execute("SELECT key, value FROM settings;") as cur:
            rows = await cur.fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}


class SponsorRepo:
    """Управление каналами спонсоров для обязательной подписки."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def add_channel(
        self,
        chat_id: str,
        title: str,
        invite_url: str,
    ) -> SponsorChannel:
        cur = await self._conn.execute(
            """
            INSERT INTO sponsor_channels (chat_id, title, invite_url, is_active)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(chat_id) DO UPDATE SET
                title = excluded.title,
                invite_url = excluded.invite_url,
                is_active = 1;
            """,
            (chat_id.strip(), title.strip(), invite_url.strip()),
        )
        await self._conn.commit()
        async with self._conn.execute(
            "SELECT * FROM sponsor_channels WHERE chat_id = ?;",
            (chat_id.strip(),),
        ) as q:
            row = await q.fetchone()
        assert row is not None
        return SponsorChannel.from_row(row)

    async def list_channels(self, only_active: bool = True) -> list[SponsorChannel]:
        sql = "SELECT * FROM sponsor_channels"
        if only_active:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY id ASC;"
        async with self._conn.execute(sql) as cur:
            rows = await cur.fetchall()
        return [SponsorChannel.from_row(r) for r in rows]

    async def toggle_channel(self, channel_id: int) -> SponsorChannel | None:
        await self._conn.execute(
            """
            UPDATE sponsor_channels
            SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END
            WHERE id = ?;
            """,
            (channel_id,),
        )
        await self._conn.commit()
        async with self._conn.execute(
            "SELECT * FROM sponsor_channels WHERE id = ?;",
            (channel_id,),
        ) as cur:
            row = await cur.fetchone()
        return SponsorChannel.from_row(row) if row else None

    async def delete_channel(self, channel_id: int) -> bool:
        cur = await self._conn.execute(
            "DELETE FROM sponsor_channels WHERE id = ?;",
            (channel_id,),
        )
        await self._conn.commit()
        return cur.rowcount > 0


class OrderRepo:
    """Управление заказами Stars и Premium."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create_order(
        self,
        user_id: int,
        product_type: str,
        quantity: int,
        target_username: str,
        amount_kopeks: int,
        payment_source: str,
        status: str = "awaiting_payment",
    ) -> Order:
        cur = await self._conn.execute(
            """
            INSERT INTO orders (
                user_id, product_type, quantity, target_username,
                amount_kopeks, payment_source, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                user_id,
                product_type,
                quantity,
                target_username,
                amount_kopeks,
                payment_source,
                status,
            ),
        )
        await self._conn.commit()
        order = await self.get_order(int(cur.lastrowid))
        assert order is not None
        return order

    async def get_order(self, order_id: int) -> Order | None:
        async with self._conn.execute(
            "SELECT * FROM orders WHERE id = ?;",
            (order_id,),
        ) as cur:
            row = await cur.fetchone()
        return Order.from_row(row) if row else None

    async def list_user_orders(self, user_id: int, limit: int = 10) -> list[Order]:
        async with self._conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?;",
            (user_id, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [Order.from_row(r) for r in rows]

    async def list_orders_by_status(self, status: str, limit: int = 20) -> list[Order]:
        async with self._conn.execute(
            "SELECT * FROM orders WHERE status = ? ORDER BY id ASC LIMIT ?;",
            (status, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [Order.from_row(r) for r in rows]

    async def update_order_status(
        self,
        order_id: int,
        status: str,
        external_tx_id: str | None = None,
        error_message: str | None = None,
    ) -> Order | None:
        await self._conn.execute(
            """
            UPDATE orders
            SET status = ?,
                external_tx_id = COALESCE(?, external_tx_id),
                error_message = ?,
                updated_at = datetime('now')
            WHERE id = ?;
            """,
            (status, external_tx_id, error_message, order_id),
        )
        await self._conn.commit()
        return await self.get_order(order_id)

    async def get_stats(self) -> dict[str, Any]:
        async with self._conn.execute(
            """
            SELECT
                COUNT(*) AS total_orders,
                COALESCE(SUM(CASE WHEN status IN ('completed', 'manual_pending', 'paid') THEN amount_kopeks ELSE 0 END), 0) AS revenue_kopeks,
                SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_orders,
                SUM(CASE WHEN status = 'manual_pending' THEN 1 ELSE 0 END) AS manual_pending_orders
            FROM orders;
            """
        ) as cur:
            row = await cur.fetchone()
        return {
            "total_orders": int(row["total_orders"] or 0),
            "revenue_rub": kopeks_to_rub(int(row["revenue_kopeks"] or 0)),
            "completed_orders": int(row["completed_orders"] or 0),
            "manual_pending_orders": int(row["manual_pending_orders"] or 0),
        }


class PaymentRepo:
    """Управление платежами ЮKassa с идемпотентным подтверждением."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create_payment(
        self,
        user_id: int,
        provider_payment_id: str,
        method: str,
        amount_kopeks: int,
        purpose: str,
        order_id: int | None = None,
        confirmation_url: str | None = None,
        sbp_qr_data: str | None = None,
        provider: str = "yookassa",
    ) -> Payment:
        cur = await self._conn.execute(
            """
            INSERT INTO payments (
                user_id, provider, provider_payment_id, method,
                amount_kopeks, status, purpose, order_id,
                confirmation_url, sbp_qr_data
            ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?);
            """,
            (
                user_id,
                provider,
                provider_payment_id,
                method,
                amount_kopeks,
                purpose,
                order_id,
                confirmation_url,
                sbp_qr_data,
            ),
        )
        await self._conn.commit()
        payment = await self.get_payment(int(cur.lastrowid))
        assert payment is not None
        return payment

    async def get_payment(self, payment_id: int) -> Payment | None:
        async with self._conn.execute(
            "SELECT * FROM payments WHERE id = ?;",
            (payment_id,),
        ) as cur:
            row = await cur.fetchone()
        return Payment.from_row(row) if row else None

    async def get_by_provider_id(self, provider_payment_id: str) -> Payment | None:
        async with self._conn.execute(
            "SELECT * FROM payments WHERE provider_payment_id = ?;",
            (provider_payment_id,),
        ) as cur:
            row = await cur.fetchone()
        return Payment.from_row(row) if row else None

    async def list_pending_payments(self, ttl_minutes: int = 60) -> list[Payment]:
        async with self._conn.execute(
            """
            SELECT * FROM payments
            WHERE status = 'pending'
              AND created_at >= datetime('now', ?)
            ORDER BY id ASC;
            """,
            (f"-{ttl_minutes} minutes",),
        ) as cur:
            rows = await cur.fetchall()
        return [Payment.from_row(r) for r in rows]

    async def mark_payment_succeeded_atomic(self, payment_id: int) -> bool:
        """
        Атомарно переводит платёж из pending -> succeeded.
        Если purpose == 'topup', сразу начисляет баланс пользователю в той же транзакции.
        Возвращает True только при первом успешном переходе (идемпотентность).
        """
        await self._conn.execute("BEGIN IMMEDIATE;")
        try:
            cur = await self._conn.execute(
                """
                UPDATE payments
                SET status = 'succeeded', updated_at = datetime('now')
                WHERE id = ? AND status = 'pending';
                """,
                (payment_id,),
            )
            if cur.rowcount == 0:
                await self._conn.rollback()
                return False

            async with self._conn.execute(
                "SELECT user_id, amount_kopeks, purpose FROM payments WHERE id = ?;",
                (payment_id,),
            ) as q:
                row = await q.fetchone()

            if row and row["purpose"] == "topup":
                await self._conn.execute(
                    "UPDATE users SET balance_kopeks = balance_kopeks + ? WHERE user_id = ?;",
                    (row["amount_kopeks"], row["user_id"]),
                )

            await self._conn.commit()
            return True
        except Exception:
            await self._conn.rollback()
            raise

    async def mark_payment_canceled(self, payment_id: int) -> bool:
        cur = await self._conn.execute(
            """
            UPDATE payments
            SET status = 'canceled', updated_at = datetime('now')
            WHERE id = ? AND status = 'pending';
            """,
            (payment_id,),
        )
        await self._conn.commit()
        return cur.rowcount > 0


class PackageRepo:
    """Управление пакетами Stars и Premium в каталоге."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def list_packages(
        self,
        product_type: str | None = None,
        only_active: bool = True,
    ) -> list[CatalogPackage]:
        clauses: list[str] = []
        params: list[Any] = []
        if product_type is not None:
            clauses.append("product_type = ?")
            params.append(product_type)
        if only_active:
            clauses.append("is_active = 1")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM catalog_packages {where} ORDER BY sort_order ASC, quantity ASC;"
        async with self._conn.execute(sql, tuple(params)) as cur:
            rows = await cur.fetchall()
        return [CatalogPackage.from_row(r) for r in rows]

    async def get_package(self, package_id: int) -> CatalogPackage | None:
        async with self._conn.execute(
            "SELECT * FROM catalog_packages WHERE id = ?;",
            (package_id,),
        ) as cur:
            row = await cur.fetchone()
        return CatalogPackage.from_row(row) if row else None

    async def get_by_type_and_qty(self, product_type: str, quantity: int) -> CatalogPackage | None:
        async with self._conn.execute(
            "SELECT * FROM catalog_packages WHERE product_type = ? AND quantity = ?;",
            (product_type, quantity),
        ) as cur:
            row = await cur.fetchone()
        return CatalogPackage.from_row(row) if row else None

    async def upsert_package(
        self,
        product_type: str,
        title: str,
        quantity: int,
        price_kopeks: int | None,
        sort_order: int = 100,
    ) -> CatalogPackage:
        await self._conn.execute(
            """
            INSERT INTO catalog_packages (product_type, title, quantity, price_kopeks, is_active, sort_order)
            VALUES (?, ?, ?, ?, 1, ?)
            ON CONFLICT(product_type, quantity) DO UPDATE SET
                title = excluded.title,
                price_kopeks = excluded.price_kopeks,
                is_active = 1;
            """,
            (product_type, title.strip(), quantity, price_kopeks, sort_order),
        )
        await self._conn.commit()
        pkg = await self.get_by_type_and_qty(product_type, quantity)
        assert pkg is not None
        return pkg

    async def update_price(self, package_id: int, price_kopeks: int | None) -> CatalogPackage | None:
        await self._conn.execute(
            "UPDATE catalog_packages SET price_kopeks = ? WHERE id = ?;",
            (price_kopeks, package_id),
        )
        await self._conn.commit()
        return await self.get_package(package_id)

    async def toggle_package(self, package_id: int) -> CatalogPackage | None:
        await self._conn.execute(
            """
            UPDATE catalog_packages
            SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END
            WHERE id = ?;
            """,
            (package_id,),
        )
        await self._conn.commit()
        return await self.get_package(package_id)

    async def delete_package(self, package_id: int) -> bool:
        cur = await self._conn.execute(
            "DELETE FROM catalog_packages WHERE id = ?;",
            (package_id,),
        )
        await self._conn.commit()
        return cur.rowcount > 0
