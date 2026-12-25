"""TicketHub.co.id provider — JSON API behind the site's public train search (KAI agent).

No login, captcha or proxy needed, so requests identify themselves as this bot.

Request:  POST https://tickethub.co.id/api/trains/search
          json: origin, destination, departureDate (YYYY-MM-DD), operator=KAI, adult/child/infant
Response: {"success": true, "data": [one entry per train and subclass]}

Freshness: seat numbers are refreshed in batches, not live (measured 2026-12-25).
Combine it with other providers, whose refreshes land at different minutes.
"""

from __future__ import annotations

import logging

from ..config import FlatTrainConfig
from ..models import Train
from .base import BaseProvider
from .http_util import make_client

API_URL = "https://tickethub.co.id/api/trains/search"

HEADERS = {
    "accept": "application/json",
    "user-agent": "Tiket-Kereta-Notifier (+https://github.com/faprikaa/Tiket-Kereta-Notifier)",
}


def _base_price(offer: dict) -> int:
    """KAI fare. totalFare also contains TicketHub's own fees, which would skew max_price."""
    fees = (offer.get("serviceFee") or 0) + ((offer.get("hubFee") or {}).get("amount") or 0)
    return max(0, int((offer.get("totalFare") or 0) - fees))


def _parse_trains(offers: list[dict]) -> list[Train]:
    trains: list[Train] = []
    for offer in offers:
        seats = offer.get("seatsRemaining")
        available = bool(offer.get("available")) and seats != 0
        name = (offer.get("trainName") or "").title()
        if offer.get("trainNumber"):
            name = f"{name} ({offer['trainNumber']})"
        train_class = offer.get("classType") or ""
        if offer.get("subClass"):
            train_class = f"{train_class} ({offer['subClass']})"
        trains.append(
            Train(
                name=name,
                train_class=train_class,
                price=_base_price(offer),
                departure_time=(offer.get("departureAt") or "")[11:16],
                arrival_time=(offer.get("arrivalAt") or "")[11:16],
                availability="AVAILABLE" if available else "FULL",
                seats_left=("" if seats is None else str(seats)) if available else "0",
            )
        )
    return trains


class TicketHubProvider(BaseProvider):
    provider_key = "tickethub"
    emoji = "🎟️"
    include_class_in_notify = True
    default_interval = 300.0

    def __init__(self, logger: logging.Logger, flat: FlatTrainConfig, index: int) -> None:
        super().__init__(logger, flat, index)

    async def _fetch(self) -> tuple[list[Train], str]:
        if not self.origin or not self.destination:
            raise ValueError("origin and destination required")

        self.logger.info("Searching TicketHub origin=%s dest=%s date=%s", self.origin, self.destination, self.date)

        payload = {
            "origin": self.origin,
            "destination": self.destination,
            "departureDate": self.date,
            "operator": "KAI",
            "adult": 1,
            "child": 0,
            "infant": 0,
        }
        async with make_client(self.proxy_url, 60.0) as client:
            resp = await client.post(API_URL, json=payload, headers=HEADERS)

        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from TicketHub")
        body = resp.json()
        if not body.get("success"):
            raise RuntimeError(f"TicketHub API error: {str(body)[:200]}")

        trains = _parse_trains(body.get("data") or [])
        if not trains:
            # A sold-out route still lists its trains, so an empty list is not "full".
            raise RuntimeError("TicketHub returned no trains; check the station codes and date")
        return trains, "json"
