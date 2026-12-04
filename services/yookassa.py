"""Асинхронный клиент ЮKassa API v3 (СБП и банковская карта)."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Any, Literal
import uuid
import httpx
import qrcode


PaymentMethod = Literal["sbp", "bank_card"]


class YooKassaError(RuntimeError):
    """Ошибка взаимодействия с API ЮKassa."""


@dataclass(frozen=True)
class YooKassaPaymentResult:
    provider_payment_id: str
    status: str
    confirmation_url: str | None
    sbp_qr_data: str | None


def make_qr_png(data: str) -> bytes:
    """Генерирует PNG-изображение QR-кода для оплаты по СБП."""
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class YooKassaClient:
    """Клиент ЮKassa REST API v3 на httpx."""

    BASE_URL = "https://api.yookassa.ru/v3"

    def __init__(
        self,
        shop_id: str,
        secret_key: str,
        default_return_url: str = "https://t.me",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._shop_id = shop_id
        self._secret_key = secret_key
        self._default_return_url = default_return_url
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._shop_id and self._secret_key)

    @property
    def shop_id(self) -> str:
        return self._shop_id

    @property
    def default_return_url(self) -> str:
        return self._default_return_url

    def update_credentials(
        self,
        shop_id: str,
        secret_key: str,
        return_url: str | None = None,
    ) -> None:
        """Обновляет реквизиты ЮKassa на лету без перезапуска бота."""
        self._shop_id = shop_id.strip()
        self._secret_key = secret_key.strip()
        if return_url is not None and return_url.strip():
            self._default_return_url = return_url.strip()

    async def check_connection(self) -> dict[str, Any]:
        """Проверяет валидность Shop ID и Secret Key запросом GET /v3/me."""
        if not self.is_configured:
            raise YooKassaError("ЮKassa не настроена: задайте Shop ID и Secret Key.")
        async with self._build_client() as client:
            resp = await client.get("/me")
        if resp.status_code >= 400:
            raise YooKassaError(f"Ошибка авторизации ЮKassa ({resp.status_code}): {resp.text}")
        return resp.json()

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.BASE_URL,
            auth=(self._shop_id, self._secret_key),
            timeout=20.0,
            transport=self._transport,
        )

    async def create_payment(
        self,
        amount_rub: float,
        method: PaymentMethod,
        description: str,
        metadata: dict[str, str] | None = None,
        return_url: str | None = None,
    ) -> YooKassaPaymentResult:
        if not self._shop_id or not self._secret_key:
            raise YooKassaError("ЮKassa не настроена: проверьте YOOKASSA_SHOP_ID и YOOKASSA_SECRET_KEY.")

        if method == "sbp":
            confirmation: dict[str, Any] = {"type": "qr"}
        elif method == "bank_card":
            confirmation = {
                "type": "redirect",
                "return_url": return_url or self._default_return_url,
            }
        else:
            raise ValueError(f"Неподдерживаемый метод оплаты: {method}")

        payload: dict[str, Any] = {
            "amount": {"value": f"{amount_rub:.2f}", "currency": "RUB"},
            "capture": True,
            "payment_method_data": {"type": method},
            "confirmation": confirmation,
            "description": description[:128],
            "metadata": metadata or {},
        }

        headers = {"Idempotence-Key": str(uuid.uuid4())}
        async with self._build_client() as client:
            resp = await client.post("/payments", json=payload, headers=headers)

        if resp.status_code >= 400:
            raise YooKassaError(f"Ошибка ЮKassa ({resp.status_code}): {resp.text}")

        data = resp.json()
        conf = data.get("confirmation") or {}
        confirmation_url = conf.get("confirmation_url")
        sbp_qr_data = conf.get("confirmation_data")
        if method == "sbp" and not confirmation_url and sbp_qr_data:
            confirmation_url = sbp_qr_data

        return YooKassaPaymentResult(
            provider_payment_id=str(data["id"]),
            status=str(data.get("status", "pending")),
            confirmation_url=confirmation_url,
            sbp_qr_data=sbp_qr_data,
        )

    async def get_payment_status(self, provider_payment_id: str) -> str:
        if not self._shop_id or not self._secret_key:
            raise YooKassaError("ЮKassa не настроена.")

        async with self._build_client() as client:
            resp = await client.get(f"/payments/{provider_payment_id}")

        if resp.status_code >= 400:
            raise YooKassaError(f"Ошибка проверки платежа ({resp.status_code}): {resp.text}")

        return str(resp.json().get("status", "pending"))
