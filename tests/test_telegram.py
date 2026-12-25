"""Only the configured chat may control the bot, and the bot token stays out of logs."""

import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from notifier import app, telegram_client
from notifier.cli import main
from notifier.telegram_client import Bot, TelegramClient
from notifier.webhook_server import WebhookServer


async def check_security() -> None:
    logger = logging.getLogger("security-check")
    telegram = TelegramClient("test-token", "123", logger)
    try:
        bot = Bot(telegram, logger)
        handler = AsyncMock()
        bot.register_command("/toggle", handler)
        await bot.dispatch("456", "/toggle 1")
        handler.assert_not_awaited()
        await bot.dispatch("123", "/toggle 1")
        handler.assert_awaited_once_with("123", "1")
        handler.reset_mock()

        server = WebhookServer(8080, bot, logger)
        update = {"message": {"chat": {"id": 123}, "text": "/toggle 1"}}
        header = "X-Telegram-Bot-Api-Secret-Token"
        for headers in ({}, {header: "wrong"}, {header: "é"}):
            request = SimpleNamespace(headers=headers, json=AsyncMock(return_value=update))
            response = await server._handle_webhook(request)
            assert response.status == 403
            request.json.assert_not_awaited()
        handler.assert_not_awaited()

        for payload in ([], {"message": []}, {"message": {"chat": [], "text": 7}}):
            request = SimpleNamespace(headers={header: server.secret_token}, json=AsyncMock(return_value=payload))
            response = await server._handle_webhook(request)
            assert response.status == 400

        request = SimpleNamespace(headers={header: server.secret_token}, json=AsyncMock(return_value=update))
        response = await server._handle_webhook(request)
        assert response.status == 200
        await server.stop()
        handler.assert_awaited_once_with("123", "1")

        response = SimpleNamespace(json=lambda: {"ok": True})
        with patch.object(telegram._client, "post", new=AsyncMock(return_value=response)) as post:
            await telegram.set_webhook("https://example.test/webhook", server.secret_token)
            assert post.call_args.kwargs["json"]["secret_token"] == server.secret_token
        assert WebhookServer(8080, bot, logger).secret_token != server.secret_token

        shutdown = asyncio.Event()
        shutdown.set()
        cfg = SimpleNamespace(webhook=SimpleNamespace(enabled=False))
        with patch.object(telegram, "delete_webhook", new=AsyncMock()) as delete, \
             patch.object(telegram, "send_message", new=AsyncMock()):
            await app.run_bot(logger, cfg, telegram, bot, 1, shutdown)
            delete.assert_awaited_once()
        await asyncio.sleep(0)  # Let the cancelled polling task finish.
    finally:
        await telegram.close()


def test_only_the_configured_chat_and_a_valid_secret_get_through():
    asyncio.run(check_security())


def test_token_is_not_logged_when_polling_fails(caplog):
    async def poll():
        telegram = TelegramClient("123:SECRET", "1", logging.getLogger("t"))
        reply = httpx.Response(409, json={"ok": False, "description": "Conflict: webhook is active"})
        telegram._client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: reply))
        await Bot(telegram, logging.getLogger("t")).poll_once()
        await telegram.close()

    main(["search", "GMR", "BD", "2020-01-01"])  # any command configures logging
    with caplog.at_level(logging.INFO), patch.object(telegram_client, "POLL_ERROR_DELAY", 0):
        asyncio.run(poll())
    assert "Conflict" in caplog.text
    assert "SECRET" not in caplog.text
