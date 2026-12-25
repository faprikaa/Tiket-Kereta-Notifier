"""TiketKai.com provider — AES-CBC encrypted JSON API.

Datacenter IPs usually get HTTP 403; a home connection via proxy_url works.
Several searches within a few seconds can trigger HTTP 429.
"""

from __future__ import annotations

import base64
import json
import logging

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..config import FlatTrainConfig
from ..models import Train
from .base import BaseProvider
from .http_util import make_client

API_URL = "https://sc-microservice-tiketkai.bmsecure.id/train/search"
AES_KEY = b"78455d8581f1fc41"
AES_IV = b"34f1cdf17d1aacb8"

HEADERS = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "en-US,en;q=0.9",
    "content-type": "text/plain",
    "origin": "https://m.tiketkai.com",
    "priority": "u=1, i",
    "referer": "https://m.tiketkai.com/",
    "sec-ch-ua": '"Not:A-Brand";v="99", "Microsoft Edge";v="145", "Chromium";v="145"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36 Edg/145.0.0.0"
    ),
}


def _encrypt_aes_base64(plaintext: str) -> str:
    padder = padding.PKCS7(algorithms.AES.block_size).padder()
    padded = padder.update(plaintext.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(AES_KEY), modes.CBC(AES_IV)).encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(ciphertext).decode("ascii")


GRADES = {"E": "Eksekutif", "B": "Bisnis", "K": "Ekonomi"}


def _parse_seats(availability: object) -> str:
    """Seat count as text: "0" when full, "" when available without a number."""
    text = str(availability if availability is not None else "").strip()
    if text.isdigit():
        return str(int(text))
    if text.lower() in ("tersedia", "available"):
        return ""
    return "0"  # "Habis", empty or an unknown label: never turn those into an alert


def _parse_trains(data: list[dict]) -> list[Train]:
    trains: list[Train] = []
    for tr in data:
        for seat in tr.get("seats") or []:
            seats_left = _parse_seats(seat.get("availability"))
            try:
                price = int(float(seat.get("priceAdult") or 0))
            except (TypeError, ValueError):
                price = 0
            train_class = GRADES.get(seat.get("grade", ""), "")
            if seat.get("class"):
                train_class = f"{train_class} ({seat['class']})".strip()
            trains.append(
                Train(
                    name=(tr.get("trainName") or "").title(),
                    train_class=train_class,
                    price=price,
                    departure_time=tr.get("departureTime", ""),
                    arrival_time=tr.get("arrivalTime", ""),
                    availability="FULL" if seats_left == "0" else "AVAILABLE",
                    seats_left=seats_left,
                )
            )
    return trains


class TiketKaiProvider(BaseProvider):
    provider_key = "tiketkai"
    emoji = "🚉"
    include_class_in_notify = True
    default_interval = 300.0

    def __init__(self, logger: logging.Logger, flat: FlatTrainConfig, index: int) -> None:
        super().__init__(logger, flat, index)

    async def _fetch(self) -> tuple[list[Train], str]:
        if not self.origin or not self.destination:
            raise ValueError("origin and destination required")

        self.logger.info("Searching TiketKai origin=%s dest=%s date=%s", self.origin, self.destination, self.date)

        payload = {
            "app": "TKAI",
            "via": "mobile_web",
            "date": self.date,
            "destination": self.destination,
            "origin": self.origin,
            "productCode": "WKAI",
            "deviceInfo": {
                "model": "Windows NT 10.0",
                "versionCode": 10037,
                "versionName": "1.3.0",
            },
        }
        encrypted = _encrypt_aes_base64(json.dumps(payload))

        async with make_client(self.proxy_url, 120.0) as client:
            resp = await client.post(API_URL, content=encrypted, headers=HEADERS)

        if resp.status_code == 403:
            raise RuntimeError("⚠️ TiketKai refuses this IP (HTTP 403)! Try using proxy_url in config")
        if resp.status_code == 429:
            raise RuntimeError("TiketKai says too many requests (HTTP 429); raise interval or watch fewer trains")
        if resp.status_code != 200:
            raise RuntimeError(f"TiketKai API HTTP {resp.status_code}: {resp.text[:200]}")

        body = resp.json()
        rc = body.get("rc")
        if rc != "00":
            raise RuntimeError(f"API RC: {rc}")

        data = body.get("data")
        if isinstance(data, str):
            raise RuntimeError(f"API message: {data}")

        return _parse_trains(data or []), "edge145"  # ponytail: keep in sync with HEADERS above
