"""`python main.py init`: ask a few questions and write config.yml."""

from __future__ import annotations

import getpass
import logging
import os
from datetime import datetime

import httpx
import yaml

from . import stations
from .config import ConfigError, FlatTrainConfig
from .providers import DEFAULT_PROVIDERS, build_provider
from .telegram_client import TelegramClient
from .utils import today_wib

HEADER = """# yaml-language-server: $schema=./config.schema.json
# Penjelasan semua isian: docs/konfigurasi.md
# File ini berisi token bot. Jangan dibagikan atau di-commit.

"""


async def run(path: str) -> int:
    if os.path.exists(path):
        raise ConfigError(f"{path} sudah ada, jadi tidak ditimpa. Edit langsung, atau pindahkan dulu.")

    token, chat_id = await _ask_telegram()
    known = await _load_stations()
    origin = _ask_station("Stasiun asal (nama kota atau kode)", known)
    destination = _ask_station("Stasiun tujuan (nama kota atau kode)", known)
    date = _ask_date()
    name = await _ask_train(origin, destination, date)
    price = _ask_number("Harga maksimal per orang, dalam rupiah (kosong = berapa pun)")

    train: dict = {"name": name, "origin": origin, "destination": destination, "date": date, "interval": 300}
    if price:
        train["max_price"] = price
    train["providers"] = list(DEFAULT_PROVIDERS)
    write_config(path, {"telegram": {"bot_token": token, "chat_id": chat_id}, "trains": [train]})

    print(f"\n✅ {path} selesai dibuat.\n")
    print("Tes dulu      : .venv/bin/python main.py check --send")
    print("Mulai memantau: .venv/bin/python main.py")
    return 0


def write_config(path: str, data: dict) -> None:
    """Create the file readable by its owner only: it holds the bot token."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(HEADER + yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


async def _ask_telegram() -> tuple[str, str]:
    print("1. Buka https://t.me/BotFather, kirim /newbot, lalu salin token yang diberikan.")
    while True:
        token = getpass.getpass("   Token bot (tidak tampil saat diketik): ").strip()
        telegram = TelegramClient(token, "", logging.getLogger("notifier"))
        try:
            username = (await telegram.get_me())["username"]
            print(f"2. Buka https://t.me/{username} dan kirim pesan apa saja.")
            return token, await _ask_chat_id(telegram)
        except httpx.HTTPError as e:
            print(f"   ❌ Telegram tidak bisa dihubungi ({type(e).__name__}). Coba lagi.")
        except (RuntimeError, ValueError):
            print("   ❌ Token ditolak Telegram. Coba lagi.")
        finally:
            await telegram.close()


async def _ask_chat_id(telegram: TelegramClient) -> str:
    while True:
        answer = input("   Tekan Enter kalau sudah, atau ketik chat ID sendiri: ").strip()
        if answer.lstrip("-").isdigit():
            return answer
        try:
            updates = await telegram.get_updates()
        except RuntimeError:
            print("   Bot ini sedang dipakai program lain, jadi pesannya tidak bisa dibaca. Ketik chat ID-nya.")
            continue
        chats = {u["message"]["chat"]["id"]: u["message"]["chat"] for u in updates if "message" in u}
        # Anyone can message a bot, so the user confirms which chat gets control.
        for chat_id, chat in reversed(chats.items()):
            label = chat.get("title") or " ".join(filter(None, (chat.get("first_name"), chat.get("last_name"))))
            if _yes(f"   Kirim notifikasi ke '{label}' ({chat_id})?"):
                return str(chat_id)
        print("   Belum ada pesan yang cocok. Kirim pesan ke bot, lalu coba lagi.")


async def _load_stations() -> list[stations.Station]:
    try:
        return await stations.fetch_stations()
    except (httpx.HTTPError, KeyError, ValueError):
        print("   Daftar stasiun tidak bisa diambil, jadi isi kode stasiunnya langsung (contoh: GMR).")
        return []


def _ask_station(question: str, known: list[stations.Station]) -> str:
    while True:
        answer = input(f"{question}: ").strip()
        if not answer:
            continue
        if not known:
            return answer.upper()
        found = stations.find(known, answer)
        if len(found) == 1:
            print(f"   {found[0]}")
            return found[0].code
        for station in found:
            print(f"   {station}")
        print("   Ketik kodenya dari daftar di atas." if found else "   Tidak ketemu. Coba nama kota lain.")


def _ask_date() -> str:
    while True:
        answer = input("Tanggal berangkat (YYYY-MM-DD): ").strip()
        try:
            date = datetime.strptime(answer, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            print("   Formatnya YYYY-MM-DD, contoh 2027-01-31.")
            continue
        if date >= today_wib():
            return date
        print("   Tanggal itu sudah lewat.")


async def _ask_train(origin: str, destination: str, date: str) -> str:
    print("   Mengambil daftar kereta...")
    names: list[str] = []
    for key in DEFAULT_PROVIDERS:
        flat = FlatTrainConfig("*", origin, destination, date, 300, "", 0, 0, 0, key, "")
        try:
            trains = await build_provider(logging.getLogger("notifier"), flat, 1).search_all()
        except Exception:  # noqa: BLE001 - only a convenience list, the next provider may have it
            continue
        # "Bengawan (282)" -> "Bengawan": other providers write the number differently.
        names = sorted({t.name.split(" (")[0] for t in trains})
        break
    if names:
        print("   Kereta di rute ini: " + ", ".join(names))
    else:
        print("   Belum ada daftar kereta untuk rute dan tanggal ini.")
    while True:
        answer = input("Nama kereta (kosong = semua): ").strip()
        if not answer:
            return "any"
        if not names or any(answer.lower() in n.lower() for n in names):
            return answer
        print("   Kereta itu tidak ada di daftar.")


def _ask_number(question: str) -> int:
    while True:
        answer = input(f"{question}: ").strip().replace(".", "")
        if not answer:
            return 0
        if answer.isdigit():
            return int(answer)
        print("   Isi dengan angka, contoh 350000.")


def _yes(question: str) -> bool:
    return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "ya", "yes")
