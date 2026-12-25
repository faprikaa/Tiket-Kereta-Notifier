"""Command line: run (default), init, search, stations, check."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import asdict

import httpx

from . import app, stations, wizard
from .config import BrowserConfig, Config, ConfigError, ProviderEntry, TelegramConfig, TrainConfig, WebhookConfig
from .config import flatten, load
from .models import Train
from .preflight import PreflightError, check as preflight_check
from .providers import DEFAULT_PROVIDERS, PROVIDERS
from .telegram_client import TelegramClient
from .utils import format_price, today_wib, truncate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py", description="Pantau sisa kursi kereta dan kirim kabar lewat Telegram."
    )
    parser.add_argument("-c", "--config", default="config.yml", help="lokasi config (default: config.yml)")
    parser.set_defaults(command="run")
    sub = parser.add_subparsers(metavar="perintah")

    def add(name: str, text: str, *, config: bool = True) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(command=name)
        if config:  # SUPPRESS keeps `-c` given before the command
            p.add_argument("-c", "--config", default=argparse.SUPPRESS, help="lokasi config")
        return p

    add("run", "jalankan pemantauan (sama dengan tanpa perintah)")
    add("init", "buat config.yml lewat tanya jawab")
    check = add("check", "cek config, provider, dan bot Telegram tanpa mulai memantau")
    check.add_argument("--send", action="store_true", help="kirim satu pesan tes ke Telegram")

    search = add("search", "cari kursi sekali jalan, tanpa config dan tanpa Telegram", config=False)
    search.add_argument("origin", help="kode stasiun asal, contoh GMR")
    search.add_argument("destination", help="kode stasiun tujuan, contoh BD")
    search.add_argument("date", help="tanggal, YYYY-MM-DD")
    search.add_argument("--train", default="*", help="nama kereta (default: semua)")
    search.add_argument("--providers", default=",".join(DEFAULT_PROVIDERS),
                        help=f"pisahkan dengan koma. Pilihan: {', '.join(PROVIDERS)}")
    search.add_argument("--proxy", default="", help="contoh: socks5h://127.0.0.1:1080")
    search.add_argument("--json", action="store_true", help="keluaran JSON, termasuk kereta yang habis")

    station = add("stations", "cari kode stasiun", config=False)
    station.add_argument("query", help="nama kota atau stasiun, contoh: bandung")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    verbose = args.command == "run"
    logging.basicConfig(level=logging.INFO if verbose else logging.CRITICAL,
                        format="%(asctime)s %(levelname)s %(message)s")
    # httpx logs full URLs at INFO, and Telegram URLs contain the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        return asyncio.run(COMMANDS[args.command](args))
    except ConfigError as e:
        print(f"❌ {e}", file=sys.stderr)
        return app.EXIT_CONFIG
    except (KeyboardInterrupt, EOFError):
        print("\nDibatalkan.", file=sys.stderr)
        return 130


async def _run(args: argparse.Namespace) -> int:
    return await app.run(load(args.config), logging.getLogger("notifier"))


async def _init(args: argparse.Namespace) -> int:
    return await wizard.run(args.config)


async def _stations(args: argparse.Namespace) -> int:
    try:
        found = stations.find(await stations.fetch_stations(), args.query)
    except (httpx.HTTPError, KeyError, ValueError) as e:
        print(f"❌ Daftar stasiun tidak bisa diambil: {e}", file=sys.stderr)
        return 1
    for s in found:
        print(s)
    if not found:
        print(f"Tidak ada stasiun yang cocok dengan '{args.query}'.", file=sys.stderr)
    return 0 if found else 1


async def _search(args: argparse.Namespace) -> int:
    train = TrainConfig(
        name=args.train, origin=args.origin.upper(), destination=args.destination.upper(), date=args.date,
        providers=[ProviderEntry(p.strip(), args.proxy) for p in args.providers.split(",") if p.strip()],
    )
    train.validate()
    if train.date < today_wib():
        raise ConfigError(f"tanggal {train.date} sudah lewat")
    cfg = Config(TelegramConfig(), WebhookConfig(), BrowserConfig(), [train])

    results = await _search_each(cfg)
    if args.json:
        print(json.dumps([
            {"provider": name, "error": str(r) if isinstance(r, Exception) else None,
             "trains": [] if isinstance(r, Exception) else [{**asdict(t), "available": t.is_available} for t in r]}
            for name, r in results
        ], ensure_ascii=False, indent=2))
    else:
        print(f"{train.origin} → {train.destination} [{train.date}]")
        for name, r in results:
            print(f"\n{name}")
            print(_describe(r))
    return 0 if any(not isinstance(r, Exception) for _, r in results) else 1


async def _check(args: argparse.Namespace) -> int:
    cfg = load(args.config)
    cfg.validate()
    for t in cfg.drop_past_trains():
        print(f"⚠️  {t.name} [{t.date}] dilewati, tanggalnya sudah lewat")
    try:
        preflight_check(cfg)
    except PreflightError as e:
        raise ConfigError(str(e)) from e
    print(f"✅ {args.config}: {len(cfg.trains)} kereta, {len(cfg.flat_trains)} pemantauan")

    ok = await _check_telegram(cfg, args.send)
    results = await _search_each(cfg)
    for flat, (name, r) in zip(cfg.flat_trains, results):
        print(f"\n{flat.name} {flat.origin} → {flat.destination} [{flat.date}] via {name}")
        print(_describe(r))

    # A train is covered while one of its providers works and knows it.
    working = {(f.name, f.origin, f.destination, f.date) for f, (_, r) in zip(cfg.flat_trains, results)
               if not isinstance(r, Exception) and r}
    uncovered = [t for t in cfg.trains if (t.name, t.origin, t.destination, t.date) not in working]
    for t in uncovered:
        print(f"\n❌ {t.name} [{t.date}]: tidak ada provider yang menemukan kereta ini", file=sys.stderr)
    return 0 if ok and not uncovered else 1


async def _check_telegram(cfg: Config, send: bool) -> bool:
    telegram = TelegramClient(cfg.telegram.bot_token, cfg.telegram.chat_id, logging.getLogger("notifier"))
    try:
        username = (await telegram.get_me())["username"]
        await telegram.get_chat(cfg.telegram.chat_id)
        if send and not await telegram.send_message("✅ Tes dari Tiket Kereta Notifier"):
            raise RuntimeError("pesan tes tidak terkirim")
    except (httpx.HTTPError, RuntimeError, ValueError) as e:
        # str(e) of an httpx error may hold the URL, and with it the token.
        reason = type(e).__name__ if isinstance(e, httpx.HTTPError) else e
        print(f"❌ Telegram: {reason}. Kalau 'chat not found', kirim pesan ke bot kamu dulu.", file=sys.stderr)
        return False
    finally:
        await telegram.close()
    print(f"✅ Telegram: @{username} bisa menghubungi chat di config" + (", pesan tes terkirim" if send else ""))
    return True


async def _search_each(cfg: Config) -> list[tuple[str, list[Train] | Exception]]:
    """Search every configured train on every provider; errors are returned, not raised."""
    flatten(cfg)
    providers, bk_queue = await app.build_providers(logging.getLogger("notifier"), cfg)
    try:
        results = await asyncio.gather(*(p.search() for p in providers), return_exceptions=True)
    finally:
        if bk_queue is not None:
            await bk_queue.close()
    for r in results:
        if isinstance(r, BaseException) and not isinstance(r, Exception):
            raise r
    return [(p.provider_key, r) for p, r in zip(providers, results)]


def _describe(result: list[Train] | Exception) -> str:
    if isinstance(result, Exception):
        message = " ".join(str(result).split()) or type(result).__name__  # some errors quote whole HTML pages
        return f"  ❌ {truncate(message, 160)}"
    seats = sorted((t for t in result if t.is_available), key=lambda t: t.departure_time)
    lines = [f"  ✅ {t.departure_time:>5}  {t.name} [{t.train_class}]  {t.seats_text} @ {format_price(t.price)}"
             for t in seats]
    sold_out = len(result) - len(seats)
    if not result:
        lines.append("  ⛔ Tidak ada kereta yang cocok")
    elif sold_out:
        lines.append(f"  ⛔ {sold_out} lainnya habis" if seats else f"  ⛔ Habis semua ({sold_out} pilihan)")
    return "\n".join(lines)


COMMANDS = {
    "run": _run, "init": _init, "search": _search, "stations": _stations, "check": _check,
}
