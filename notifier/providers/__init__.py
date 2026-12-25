"""Provider registry: the only place that lists which providers exist.

To add one, write a module next to this file and add its class to _ALL. Config
validation, the bot and the CLI read PROVIDERS. config.schema.json and
docs/provider.md repeat the names for editors and people; the tests fail when
they fall behind.
"""

from __future__ import annotations

import logging

from ..config import FlatTrainConfig
from .base import BaseProvider
from .bookingkai import BookingKaiProvider
from .bookingtogo import BookingToGoProvider
from .browser_queue import BrowserQueue
from .tickethub import TicketHubProvider
from .tiketcom import TiketcomProvider
from .tiketkai import TiketKaiProvider
from .tiketkeretaapi import TiketKeretaApiProvider
from .traveloka import TravelokaProvider

_ALL: tuple[type[BaseProvider], ...] = (
    TicketHubProvider,
    TiketKeretaApiProvider,
    BookingToGoProvider,
    TravelokaProvider,
    TiketKaiProvider,
    TiketcomProvider,
    BookingKaiProvider,
)

PROVIDERS: dict[str, type[BaseProvider]] = {cls.provider_key: cls for cls in _ALL}

# Work from any server: no proxy, no browser. Used by `init` and `search`.
DEFAULT_PROVIDERS = ("tickethub", "tiketkeretaapi")


def build_provider(
    logger: logging.Logger, flat: FlatTrainConfig, index: int, bk_queue: BrowserQueue | None = None
) -> BaseProvider:
    cls = PROVIDERS[flat.provider_name]
    if cls is BookingKaiProvider:
        return BookingKaiProvider(logger, flat, index, bk_queue)
    return cls(logger, flat, index)
