"""TiketKeretaApi.com provider — public HTML search page (KAI agent / OTA).

The site exposes its train search as a plain HTML POST (no login, no captcha,
no Cloudflare challenge on the search endpoint), so one request returns every
train, subclass, price and remaining-seat label for a route+date.

Request:  POST https://www.tiketkeretaapi.com/train/search
          form: dari, ke, checkin, checkout (YYYY-MM-DD), pp=0, dewasa=1, bayi=0
Response: HTML, one card per train/subclass starting with `<div class="keretalist"`.

Freshness: the site caches each route+date for 30 minutes (measured 2026-12-25 on
four routes: the slow, uncached response came back every 30 minutes, and seat
numbers only changed then). Other sources are batched too, so combine them.
"""

from __future__ import annotations

import asyncio
import logging
import re

from ..config import FlatTrainConfig
from ..models import Train
from .base import BaseProvider
from .http_util import make_client

SEARCH_URL = "https://www.tiketkeretaapi.com/train/search"

HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36"
    ),
    "referer": "https://www.tiketkeretaapi.com/",
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "accept-language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}

_CARD_SPLIT = '<div class="keretalist"'
_RE_NAME = re.compile(r'isinamekta">\s*([^<]+?)\s*</div>')
_RE_CLASS = re.compile(r'isikelaskta">\s*([^<]+?)\s*</span>')
_RE_FARE = re.compile(r'hargakta[^>]*>Rp\s*([\d.]+)')
_RE_TIME = re.compile(r'isijamawal">\s*(\d{2}:\d{2})')
_RE_AVAIL = re.compile(r'sisakta">\s*([^<]*?)\s*<')
_RE_SEATS = re.compile(r'Sisa\s+(\d+)\s+kursi', re.I)

_BLOCK_MARKERS = ("just a moment", "attention required", "cf-challenge", "captcha", "access denied")


def _parse_price(raw: str) -> int:
    digits = re.sub(r"[^\d]", "", raw or "")
    return int(digits) if digits else 0


def _parse_trains(html: str) -> list[Train]:
    trains: list[Train] = []
    for card in html.split(_CARD_SPLIT)[1:]:
        name_m = _RE_NAME.search(card)
        fare_m = _RE_FARE.search(card)
        if not name_m or not fare_m:
            continue  # the "no trains found" page still renders one empty card

        times = _RE_TIME.findall(card)
        class_m = _RE_CLASS.search(card)
        avail_m = _RE_AVAIL.search(card)
        avail_label = avail_m.group(1) if avail_m else ""

        seats_m = _RE_SEATS.search(avail_label)
        if seats_m:
            seats_left = seats_m.group(1)
            availability = "AVAILABLE" if int(seats_left) > 0 else "FULL"
        elif avail_label.lower() == "tersedia":
            seats_left = ""  # plenty left; the site only shows a count when few remain
            availability = "AVAILABLE"
        else:
            # Missing or unfamiliar label. Never turn a wording we don't know into an alert.
            seats_left = "0"
            availability = "FULL"

        trains.append(
            Train(
                name=name_m.group(1),
                train_class=class_m.group(1) if class_m else "",
                price=_parse_price(fare_m.group(1)),
                departure_time=times[0] if times else "",
                arrival_time=times[1] if len(times) > 1 else "",
                availability=availability,
                seats_left=seats_left,
            )
        )
    return trains


class TiketKeretaApiProvider(BaseProvider):
    provider_key = "tiketkeretaapi"
    emoji = "🚆"
    include_class_in_notify = True
    default_interval = 300.0  # polling faster gains nothing, see Freshness above

    def __init__(self, logger: logging.Logger, flat: FlatTrainConfig, index: int) -> None:
        super().__init__(logger, flat, index)

    async def _fetch(self) -> tuple[list[Train], str]:
        if not self.origin or not self.destination:
            raise ValueError("origin and destination required")

        self.logger.info(
            "Searching TiketKeretaApi.com origin=%s dest=%s date=%s",
            self.origin, self.destination, self.date,
        )

        data = {
            "dari": self.origin,
            "ke": self.destination,
            "checkin": self.date,
            "checkout": self.date,
            "pp": "0",
            "dewasa": "1",
            "bayi": "0",
        }

        async with make_client(self.proxy_url, timeout=60) as client:
            resp = await asyncio.wait_for(
                client.post(SEARCH_URL, data=data, headers=HEADERS),
                timeout=60,
            )

        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from TiketKeretaApi.com")

        html = resp.text
        low = html[:4000].lower()
        if any(marker in low for marker in _BLOCK_MARKERS):
            raise RuntimeError("⚠️ TiketKeretaApi.com is blocked by Cloudflare/Captcha! Try using proxy_url in config")

        trains = _parse_trains(html)
        if not trains:
            raise RuntimeError("no trains parsed from TiketKeretaApi.com response")

        return trains, "html"
