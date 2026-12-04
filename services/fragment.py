"""Интеграция с Fragment + TON для автовыдачи TG Stars и TG Premium."""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Any
import httpx

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FragmentDeliveryResult:
    success: bool
    tx_id: str | None = None
    error: str | None = None


class FragmentClient:
    """Клиент Fragment API + отправка TON-транзакции через tonutils."""

    API_URL = "https://fragment.com/api"

    def __init__(
        self,
        fragment_hash: str,
        fragment_cookies: str,
        ton_mnemonic: str,
        ton_api_key: str = "",
        wallet_version: str = "v4r2",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._hash = fragment_hash
        self._cookies = fragment_cookies
        self._mnemonic = ton_mnemonic
        self._ton_api_key = ton_api_key
        self._wallet_version = wallet_version
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._hash and self._cookies and self._mnemonic)

    @property
    def fragment_hash(self) -> str:
        return self._hash

    @property
    def has_cookies(self) -> bool:
        return bool(self._cookies)

    @property
    def mnemonic_words_count(self) -> int:
        return len(self._mnemonic.split()) if self._mnemonic else 0

    @property
    def has_ton_api_key(self) -> bool:
        return bool(self._ton_api_key)

    @property
    def wallet_version(self) -> str:
        return self._wallet_version

    def update_credentials(
        self,
        fragment_hash: str | None = None,
        fragment_cookies: str | None = None,
        ton_mnemonic: str | None = None,
        ton_api_key: str | None = None,
        wallet_version: str | None = None,
    ) -> None:
        """Обновляет настройки Fragment/TON на лету без перезапуска бота."""
        if fragment_hash is not None:
            self._hash = fragment_hash.strip()
        if fragment_cookies is not None:
            self._cookies = fragment_cookies.strip()
        if ton_mnemonic is not None:
            self._mnemonic = " ".join(ton_mnemonic.strip().split())
        if ton_api_key is not None:
            self._ton_api_key = ton_api_key.strip()
        if wallet_version is not None and wallet_version.strip().lower() in ("v4r2", "v5r1"):
            self._wallet_version = wallet_version.strip().lower()

    async def check_connection(self, test_username: str = "durov") -> dict[str, str]:
        """Проверяет валидность Hash/Cookies запросом к Fragment и формат seed-фразы."""
        if not self.is_configured:
            raise RuntimeError(
                "Fragment не настроен: задайте Hash, Cookies и TON Mnemonic."
            )
        words_count = self.mnemonic_words_count
        if words_count not in (12, 24):
            raise RuntimeError(
                f"Неверная длина TON Mnemonic ({words_count} слов). Ожидается 24 или 12 слов."
            )
        search = await self._post_fragment(
            {
                "method": "searchStarsRecipient",
                "query": test_username.lstrip("@"),
                "quantity": "50",
            }
        )
        recipient = (search.get("found") or {}).get("recipient")
        if not recipient:
            raise RuntimeError(
                "Fragment API ответил без получателя — проверьте актуальность Cookies и Hash."
            )
        return {
            "recipient": str(recipient),
            "wallet_version": self._wallet_version,
            "words": str(words_count),
        }

    def _headers(self) -> dict[str, str]:
        return {
            "Cookie": self._cookies,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://fragment.com",
            "Referer": "https://fragment.com/",
        }

    async def _post_fragment(self, data: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
            resp = await client.post(
                f"{self.API_URL}?hash={self._hash}",
                data=data,
                headers=self._headers(),
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Fragment HTTP {resp.status_code}")
        payload = resp.json()
        if "error" in payload and payload["error"]:
            raise RuntimeError(f"Fragment error: {payload['error']}")
        return payload

    async def _send_ton_transaction(
        self,
        destination: str,
        amount_nano: int,
        payload_b64: str | None,
    ) -> str:
        """Отправляет TON-транзакцию через tonutils (WalletV4R2 / WalletV5R1)."""
        from tonutils.client import TonapiClient, ToncenterV2Client
        from tonutils.wallet import WalletV4R2, WalletV5R1

        if self._ton_api_key:
            client = TonapiClient(api_key=self._ton_api_key, is_testnet=False)
        else:
            client = ToncenterV2Client(is_testnet=False)

        mnemonics = self._mnemonic.split()
        wallet_cls = WalletV5R1 if self._wallet_version == "v5r1" else WalletV4R2
        wallet, _, _, _ = wallet_cls.from_mnemonic(client, mnemonics)

        body: Any = None
        if payload_b64:
            padded = payload_b64 + "=" * (-len(payload_b64) % 4)
            raw_bytes = base64.b64decode(padded)
            try:
                from ton_core import Cell

                body = Cell.one_from_boc(raw_bytes)
            except Exception:
                body = raw_bytes.decode("utf-8", errors="ignore")

        amount_ton = amount_nano / 1_000_000_000
        tx_hash = await wallet.transfer(
            destination=destination,
            amount=amount_ton,
            body=body,
        )
        return str(tx_hash)

    @staticmethod
    def _extract_ton_transfer(link_resp: dict[str, Any]) -> tuple[str, int, str | None]:
        tx = link_resp.get("transaction") or {}
        messages = tx.get("messages") or []
        if not messages:
            raise RuntimeError("Fragment не вернул параметры TON-транзакции")
        msg = messages[0]
        address = str(msg["address"])
        amount_nano = int(msg["amount"])
        payload_b64 = msg.get("payload")
        return address, amount_nano, payload_b64

    async def deliver_stars(self, username: str, quantity: int) -> FragmentDeliveryResult:
        """Автоматически покупает и отправляет Telegram Stars через Fragment."""
        if not self.is_configured:
            return FragmentDeliveryResult(
                success=False,
                error="Fragment/TON не настроен (переключено на ручную выдачу).",
            )

        clean_username = username.lstrip("@").strip()
        try:
            search = await self._post_fragment(
                {
                    "method": "searchStarsRecipient",
                    "query": clean_username,
                    "quantity": str(quantity),
                }
            )
            recipient = (search.get("found") or {}).get("recipient")
            if not recipient:
                return FragmentDeliveryResult(
                    success=False,
                    error=f"Пользователь @{clean_username} не найден на Fragment.",
                )

            init_req = await self._post_fragment(
                {
                    "method": "initBuyStarsRequest",
                    "recipient": recipient,
                    "quantity": str(quantity),
                }
            )
            req_id = init_req.get("req_id")
            if not req_id:
                return FragmentDeliveryResult(
                    success=False,
                    error="Fragment не вернул req_id для покупки Stars.",
                )

            link_resp = await self._post_fragment(
                {
                    "method": "getBuyStarsLink",
                    "id": req_id,
                    "show_sender": "0",
                }
            )
            address, amount_nano, payload_b64 = self._extract_ton_transfer(link_resp)
            tx_id = await self._send_ton_transaction(address, amount_nano, payload_b64)
            return FragmentDeliveryResult(success=True, tx_id=tx_id)
        except Exception as exc:
            logger.exception("Ошибка автовыдачи Stars через Fragment для @%s", clean_username)
            return FragmentDeliveryResult(success=False, error=str(exc))

    async def deliver_premium(self, username: str, months: int) -> FragmentDeliveryResult:
        """Автоматически покупает и отправляет Telegram Premium через Fragment."""
        if not self.is_configured:
            return FragmentDeliveryResult(
                success=False,
                error="Fragment/TON не настроен (переключено на ручную выдачу).",
            )

        clean_username = username.lstrip("@").strip()
        try:
            search = await self._post_fragment(
                {
                    "method": "searchPremiumGiftRecipient",
                    "query": clean_username,
                    "months": str(months),
                }
            )
            recipient = (search.get("found") or {}).get("recipient")
            if not recipient:
                return FragmentDeliveryResult(
                    success=False,
                    error=f"Пользователь @{clean_username} недоступен для подарка Premium.",
                )

            init_req = await self._post_fragment(
                {
                    "method": "initGiftPremiumRequest",
                    "recipient": recipient,
                    "months": str(months),
                }
            )
            req_id = init_req.get("req_id")
            if not req_id:
                return FragmentDeliveryResult(
                    success=False,
                    error="Fragment не вернул req_id для покупки Premium.",
                )

            link_resp = await self._post_fragment(
                {
                    "method": "getGiftPremiumLink",
                    "id": req_id,
                    "show_sender": "0",
                }
            )
            address, amount_nano, payload_b64 = self._extract_ton_transfer(link_resp)
            tx_id = await self._send_ton_transaction(address, amount_nano, payload_b64)
            return FragmentDeliveryResult(success=True, tx_id=tx_id)
        except Exception as exc:
            logger.exception("Ошибка автовыдачи Premium через Fragment для @%s", clean_username)
            return FragmentDeliveryResult(success=False, error=str(exc))
