"""booking.kai.id provider — official KAI site, read through a shared queue.

Closed since December 2026: every page only shows the "Access by KAI" notice, so
this provider returns no data. Kept in case the site reopens.
"""

from __future__ import annotations

import logging
from datetime import datetime
from urllib.parse import quote

from ..config import FlatTrainConfig
from ..models import Train
from .base import BaseProvider
from .browser_queue import BrowserQueue

MONTH_NAMES = (
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)


def _format_date_indo(date: str) -> str:
    d = datetime.strptime(date, "%Y-%m-%d")
    return f"{d.day:02d}-{MONTH_NAMES[d.month]}-{d.year}"


class BookingKaiProvider(BaseProvider):
    provider_key = "bookingkai"
    emoji = "🏛️"
    include_class_in_notify = True
    default_interval = 300.0

    def __init__(self, logger: logging.Logger, flat: FlatTrainConfig, index: int, queue: BrowserQueue) -> None:
        super().__init__(logger, flat, index)
        self.queue = queue

    async def _fetch(self) -> tuple[list[Train], str]:
        date_indo = _format_date_indo(self.date)
        search_url = (
            f"https://booking.kai.id/?origination={self.origin}&destination={self.destination}"
            f"&tanggal={quote(date_indo)}&adult=1&infant=0&submit=Cari+%26+Pesan+Tiket"
        )
        self.logger.debug("Enqueuing booking.kai.id request url=%s", search_url)
        trains, method = await self.queue.enqueue(search_url)
        self.logger.info(
            "BookingKAI search complete route=%s→%s date=%s total=%d method=%s",
            self.origin, self.destination, self.date, len(trains), method,
        )
        return trains, method
