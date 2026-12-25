"""Everything that happens while the bot runs: startup checks, schedulers, Telegram loop."""

from __future__ import annotations

import asyncio
import logging
import signal

from . import preflight
from .bot_commands import register_commands
from .config import Config, ConfigError, FlatTrainConfig
from .providers import BrowserQueue, build_provider
from .providers.base import BaseProvider
from .telegram_client import Bot, TelegramClient
from .tunnel import Tunnel
from .utils import is_wildcard
from .webhook_server import WebhookServer

STAGGER_DELAY = 15.0  # seconds between trains on the same provider, to avoid bursts


# Exit code for problems a restart cannot fix (bad config, unknown train). The
# systemd unit from setup.sh does not restart on it, so it won't spam Telegram.
EXIT_CONFIG = 2


class StartupError(Exception):
    pass


async def run(cfg: Config, logger: logging.Logger) -> int:
    """Run until SIGINT/SIGTERM. Returns the process exit code."""
    try:
        cfg.validate()
        for train in cfg.drop_past_trains():
            logger.warning("Skipping train, date has passed train=%s date=%s", train.name, train.date)
        preflight.check(cfg)
    except (ConfigError, preflight.PreflightError) as e:
        logger.error("%s", e)
        return EXIT_CONFIG

    telegram = TelegramClient(cfg.telegram.bot_token, cfg.telegram.chat_id, logger)
    bot = Bot(telegram, logger)
    providers, bk_queue = await build_providers(logger, cfg)
    tasks: list[asyncio.Task] = []
    try:
        register_commands(bot, telegram, providers, cfg)

        # Trains sharing a provider start apart, so they don't all hit it at once.
        position: dict[str, int] = {}
        for provider in providers:
            n = position.get(provider.provider_key, 0)
            position[provider.provider_key] = n + 1
            tasks.append(asyncio.create_task(_run_scheduler(provider, telegram, n * STAGGER_DELAY)))
        logger.info("Started train monitors count=%d", len(providers))

        try:
            warnings = await validate_trains_exist(logger, providers, cfg)
        except StartupError as e:
            logger.error("Train validation failed: %s", e)
            await telegram.send_message(f"❌ Bot gagal start!\n{e}")
            return EXIT_CONFIG
        for warning in warnings:
            await telegram.send_message(f"⚠️ {warning}")

        shutdown = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, shutdown.set)

        await run_bot(logger, cfg, telegram, bot, len(providers), shutdown)
        logger.info("Shutdown complete")
        return 0
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if bk_queue is not None:
            await bk_queue.close()
        await telegram.close()


async def _run_scheduler(provider: BaseProvider, telegram: TelegramClient, delay: float) -> None:
    await asyncio.sleep(delay)
    await provider.start_scheduler(telegram.send_message)


async def build_providers(
    logger: logging.Logger, cfg: Config
) -> tuple[list[BaseProvider], BrowserQueue | None]:
    providers: list[BaseProvider] = []

    bk_queue: BrowserQueue | None = None
    for flat in cfg.flat_trains:
        if flat.provider_name == "bookingkai":
            bk_queue = await BrowserQueue.create(
                logger,
                flat.proxy_url,
                cfg.browser.headless,
            )
            break

    for i, flat in enumerate(cfg.flat_trains):
        provider = build_provider(logger, flat, i + 1, bk_queue)
        providers.append(provider)
        logger.info(
            "Initialized train monitor train=%s provider=%s route=%s→%s date=%s interval=%ss",
            flat.name, flat.provider_name, flat.origin, flat.destination, flat.date, flat.interval,
        )

    return providers, bk_queue


async def validate_trains_exist(logger: logging.Logger, providers: list[BaseProvider], cfg: Config) -> list[str]:
    """Check that every configured train name exists on its route.

    One provider that finds the train is enough. If every provider answered and
    none knows the name, the config is wrong: StartupError. If some errored, the
    name may still be right, so keep monitoring and return a warning for the user.
    """
    groups: dict[tuple[str, str, str, str], list[BaseProvider]] = {}
    for flat, provider in zip(cfg.flat_trains, providers):
        if flat.name and not is_wildcard(flat.name):
            groups.setdefault((flat.name, flat.origin, flat.destination, flat.date), []).append(provider)

    warnings: list[str] = []
    for (name, origin, destination, date), group in groups.items():
        available: set[str] = set()
        errors: list[str] = []
        found = False
        for provider in group:
            try:
                trains = await provider.search_all()
            except Exception as e:  # noqa: BLE001
                logger.warning("Validation failed, trying next provider train=%s provider=%s error=%s",
                               name, provider.provider_key, e)
                errors.append(f"{provider.provider_key}: {e}")
                continue
            if any(name.lower() in t.name.lower() for t in trains):
                logger.info("✓ Train found train=%s via=%s", name, provider.provider_key)
                found = True
                break
            available.update(t.name for t in trains)

        if found:
            continue
        route = f"{origin} → {destination} [{date}]"
        if not errors:
            raise StartupError(f"Kereta '{name}' tidak ada di {route}. Yang ada: {', '.join(sorted(available)) or '-'}")
        warnings.append(f"{name} {route}: belum ketemu, tapi tetap dipantau.\n" + "\n".join(e[:200] for e in errors))
    return warnings


HELP_TEXT_TEMPLATE = """🚂 Train Notifier — Monitoring {n} trains

/list - List semua kereta
/list [n] - Detail kereta #n
/check [n] - Check kereta #n (atau semua)
/all [n] - Semua kereta di rute #n
/status [n] - Status kereta #n
/history [n] [count] - History kereta #n
/toggle [n] - Pause/resume kereta #n"""


async def run_bot(logger: logging.Logger, cfg: Config, telegram: TelegramClient, bot: Bot, train_count: int, shutdown: asyncio.Event) -> None:
    help_text = HELP_TEXT_TEMPLATE.format(n=train_count)
    tunnel: Tunnel | None = None
    webhook: WebhookServer | None = None
    fallback_poll: asyncio.Task | None = None

    if cfg.webhook.enabled:
        tunnel = Tunnel(logger)
        webhook = WebhookServer(cfg.webhook.port, bot, logger)
        await webhook.start()

        async def start_tunnel() -> None:
            nonlocal fallback_poll
            try:
                public_url = await tunnel.start(f"http://127.0.0.1:{cfg.webhook.port}")
            except Exception as e:
                logger.error("Failed to start tunnel error=%s log_file=%s", e, tunnel.log_file)
                await _fall_back_to_polling(
                    logger, telegram, bot, shutdown, f"tunnel gagal start: {e}", help_text
                )
                fallback_poll = asyncio.create_task(_poll_loop(bot, shutdown))
                return

            # The health probe can fail while the tunnel is fine (egress
            # filtering, DNS still propagating). Try registering anyway —
            # Telegram's own setWebhook is the authoritative reachability test.
            note = ""
            if not tunnel.ready:
                note = f"\n⚠️ Health check tunnel gagal ({tunnel.ready_error}); webhook tetap dicoba."

            if await _register_webhook(logger, telegram, webhook, public_url, shutdown):
                await telegram.send_message(f"🚀 Bot started!\n🔗 {public_url}{note}\n\n{help_text}")
                return

            # Never leave the bot unreachable just because the tunnel hostname
            # never became resolvable — long-polling needs no inbound path.
            await _fall_back_to_polling(
                logger, telegram, bot, shutdown, "webhook tidak bisa dipasang", help_text
            )
            fallback_poll = asyncio.create_task(_poll_loop(bot, shutdown))

        asyncio.create_task(start_tunnel())
        await shutdown.wait()
        if fallback_poll is not None:
            fallback_poll.cancel()
    else:
        # Clear a webhook left by a previous run before calling getUpdates.
        await telegram.delete_webhook()
        await telegram.send_message(f"🚀 Bot started!\n\n{help_text}")
        logger.info("Bot running in long-polling mode. Press Ctrl+C to exit.")
        poll_task = asyncio.create_task(_poll_loop(bot, shutdown))
        await shutdown.wait()
        poll_task.cancel()

    logger.info("Shutting down...")
    if cfg.webhook.enabled:
        try:
            await telegram.delete_webhook()
        except Exception as e:  # noqa: BLE001
            logger.warning("delete_webhook failed error=%s", e)
        if webhook is not None:
            await webhook.stop()
        if tunnel is not None:
            await tunnel.stop()


async def _register_webhook(
    logger: logging.Logger,
    telegram: TelegramClient,
    webhook: WebhookServer,
    public_url: str,
    shutdown: asyncio.Event,
) -> bool:
    """setWebhook, retried while Telegram still can't resolve the tunnel host."""
    delays = [0, 15, 30, 60, 60, 60, 60]
    last_error = ""
    for attempt, delay in enumerate(delays, start=1):
        if delay:
            try:
                await asyncio.wait_for(shutdown.wait(), timeout=delay)
                return False  # shutting down
            except asyncio.TimeoutError:
                pass
        try:
            await telegram.set_webhook(public_url + "/webhook", webhook.secret_token)
            logger.info("Webhook registered url=%s attempts=%d", public_url, attempt)
            return True
        except Exception as e:  # noqa: BLE001
            last_error = str(e)
            logger.warning(
                "set_webhook failed attempt=%d/%d url=%s error=%s", attempt, len(delays), public_url, e
            )
    logger.error("Giving up on webhook url=%s last_error=%s", public_url, last_error)
    return False


async def _fall_back_to_polling(
    logger: logging.Logger,
    telegram: TelegramClient,
    bot: Bot,
    shutdown: asyncio.Event,
    reason: str,
    help_text: str,
) -> None:
    logger.warning("Falling back to long-polling reason=%s", reason)
    try:
        await telegram.delete_webhook()
    except Exception as e:  # noqa: BLE001
        logger.warning("delete_webhook failed error=%s", e)
    await telegram.send_message(
        f"⚠️ {reason.capitalize()} — bot jalan pakai long-polling.\n\n{help_text}"
    )


async def _poll_loop(bot: Bot, shutdown: asyncio.Event) -> None:
    while not shutdown.is_set():
        await bot.poll_once()
