"""Station code lookup ("bandung" -> BD), from TicketHub's public station list."""

from __future__ import annotations

from dataclasses import dataclass

from .providers.http_util import make_client
from .providers.tickethub import HEADERS

STATIONS_URL = "https://tickethub.co.id/api/trains/stations"


@dataclass(frozen=True)
class Station:
    code: str
    name: str
    city: str

    def __str__(self) -> str:
        return f"{self.code:<5} {self.name}, {self.city}"


async def fetch_stations() -> list[Station]:
    async with make_client("", 30.0) as client:
        resp = await client.get(STATIONS_URL, params={"operator": "KAI"}, headers=HEADERS)
    resp.raise_for_status()
    return [Station(s["stationCode"], s["station"], s["city"]) for s in resp.json()["data"]]


def find(stations: list[Station], query: str) -> list[Station]:
    """An exact code wins; otherwise every station whose name or city contains the query."""
    q = query.strip().lower()
    exact = [s for s in stations if s.code.lower() == q]
    return exact or [s for s in stations if q in s.name.lower() or q in s.city.lower()]
