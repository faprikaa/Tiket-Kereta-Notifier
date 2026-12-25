"""BookingToGo.com provider — reads the public train search page in a headless browser.

The page renders its results with JavaScript. Its JSON API wants the site's own
client credentials and its robots.txt closes that host to bots, so this provider
only opens the page a visitor would open and reads the text on it.

Page: https://www.bookingtogo.com/id/train/search?origin_code=..&destination_code=..&departure_date=YYYY-MM-DD

Freshness: seat numbers are refreshed in batches roughly every half hour (measured
2026-12-25), so the browser is started per check and closed again instead of
holding several hundred MB between checks.
"""

from __future__ import annotations

import asyncio
import logging
import re
from urllib.parse import urlencode

from ..config import FlatTrainConfig
from ..models import Train
from .base import BaseProvider

SEARCH_URL = "https://www.bookingtogo.com/id/train/search"
RESULT_TIMEOUT_MS = 25_000

# One browser at a time, however many trains use this provider.
_browser_slot = asyncio.Semaphore(1)

# Every result starts with "<train name>", "<class> (Subclass <code>)", "<seat label>".
_RE_CARD = re.compile(r"^([^\n]+)\n+([^\n(]+?) \(Subclass ([A-Z]+)\)\n+([^\n]+)\n", re.M)
_RE_TIME = re.compile(r"^(\d{2}:\d{2})$", re.M)
_RE_PRICE = re.compile(r"IDR\s*([\d.]+)\s*/\s*Pax")
_RE_SEATS = re.compile(r"Tersisa (\d+)")


def search_url(origin: str, destination: str, date: str) -> str:
    return SEARCH_URL + "?" + urlencode({
        "origin_code": origin,
        "origin_type": "station",
        "destination_code": destination,
        "destination_type": "station",
        "departure_date": date,
        "return_date": "",
        "is_round_trip": "false",
        "adult_qty": 1,
        "infant_qty": 0,
    })


def _parse_trains(text: str) -> list[Train]:
    cards = list(_RE_CARD.finditer(text))
    trains: list[Train] = []
    for i, card in enumerate(cards):
        name, klass, subclass, label = (g.strip() for g in card.groups())
        rest = text[card.end():cards[i + 1].start() if i + 1 < len(cards) else len(text)]
        times = _RE_TIME.findall(rest)
        price = _RE_PRICE.search(rest)  # sold-out trains show no price

        seats = _RE_SEATS.fullmatch(label)
        if seats:
            seats_left = str(int(seats.group(1)))
        elif label == "Tersedia":
            seats_left = ""  # plenty left; the site only counts the last seats
        else:
            seats_left = "0"  # "Habis Terjual", or a wording we don't know: never an alert

        trains.append(
            Train(
                name=name,
                train_class=f"{klass} ({subclass})",
                price=int(price.group(1).replace(".", "")) if price else 0,
                departure_time=times[0] if times else "",
                arrival_time=times[1] if len(times) > 1 else "",
                availability="FULL" if seats_left == "0" else "AVAILABLE",
                seats_left=seats_left,
            )
        )
    return trains


class BookingToGoProvider(BaseProvider):
    provider_key = "bookingtogo"
    include_class_in_notify = True
    default_interval = 300.0

    def __init__(self, logger: logging.Logger, flat: FlatTrainConfig, index: int) -> None:
        super().__init__(logger, flat, index)

    async def _fetch(self) -> tuple[list[Train], str]:
        if not self.origin or not self.destination:
            raise ValueError("origin and destination required")

        self.logger.info("Searching BookingToGo origin=%s dest=%s date=%s", self.origin, self.destination, self.date)
        async with _browser_slot:
            text = await self._page_text(search_url(self.origin, self.destination, self.date))

        trains = _parse_trains(text)
        if not trains:
            if "Pencarian Tidak Ditemukan" in text:
                raise RuntimeError("BookingToGo found no trains; check the station codes and date")
            raise RuntimeError("no trains parsed from the BookingToGo page")
        return trains, "firefox"

    async def _page_text(self, url: str) -> str:
        try:
            from camoufox.async_api import AsyncCamoufox
            from playwright.async_api import TimeoutError as PlaywrightTimeout
        except ImportError as e:
            raise RuntimeError(
                "bookingtogo needs a browser: pip install -U 'camoufox[geoip]' && python -m camoufox fetch"
            ) from e

        kwargs: dict = {"headless": True}
        if self.proxy_url:
            kwargs["proxy"] = {"server": self.proxy_url.replace("socks5h://", "socks5://", 1)}
        async with AsyncCamoufox(**kwargs) as browser:
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            try:
                await page.wait_for_function(
                    "document.body.innerText.includes('(Subclass ')", timeout=RESULT_TIMEOUT_MS
                )
            except PlaywrightTimeout:
                pass  # no results: the caller explains why from the page text
            return await page.inner_text("body")
