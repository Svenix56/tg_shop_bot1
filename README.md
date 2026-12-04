# tg_shop_bot — Telegram-бот продажи TG Stars и TG Premium

Бот на `aiogram 3.x` с обязательной проверкой подписки на ТГК спонсоров, внутренним балансом, оплатой через **ЮKassa (СБП и банковская карта)**, автовыдачей через **Fragment + TON** (с fallback на ручную выдачу админом) и встроенной админ-панелью.

## Установка и запуск

1. Создайте виртуальное окружение и установите зависимости:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Скопируйте `.env.example` в `.env` и заполните токены/реквизиты.
3. Запустите бота:
   ```bash
   python main.py
   ```
4. Запуск тестов:
   ```bash
   pytest
   ```
