#!/usr/bin/env python3
"""Offline check for the TiketKeretaApi parser, the booking.kai.id notice and provider fallback.

    .venv/bin/python scripts/test_providers_offline.py
"""
import asyncio
import logging
import pathlib
import sys
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from notifier.app import has_backup_provider
from notifier.config import Config, FlatTrainConfig
from notifier.models import Train
from notifier.providers.base import BaseProvider
from notifier.providers.bookingkai_parse import is_app_only_notice
from notifier.providers.browser_queue import BookingClosedError, BrowserQueue
from notifier.providers.tiketkeretaapi import TiketKeretaApiProvider, _parse_trains


def card(name: str, klass: str, price: str, label: str) -> str:
    return (
        '<div class="keretalist" id="kta_1"><div class="namekta">'
        f'<div class="isinamekta"> {name} </div><span class="isikelaskta"> {klass} </span></div>'
        '<div class="isijamawal">15:58</div><div class="isijamawal">00:07</div>'
        f'<div id="isfare" class="isijamawal colorkta hargakta" style="width:100%">Rp {price}</div>'
        f'<span class="sisakta"> {label} </span></div>'
    )


def flat(provider: str, date: str = "2027-01-03") -> FlatTrainConfig:
    return FlatTrainConfig("BENGAWAN", "LPN", "CKR", date, 60, "", 0, 0, 0, provider, "")


html = "<html>" + "".join((
    card("Bengawan (315)", "Ekonomi (Subkelas C)", "74.000", "Sisa 0 kursi"),
    card("Bengawan (315)", "Ekonomi (Subkelas C)", "74.000", "Sisa 2 kursi"),
    card("Argo Semeru (6)", "Eksekutif (Subkelas AA)", "765.000", "Tersedia"),
    card("Progo (253)", "Ekonomi (Subkelas CA)", "220.000", "Hubungi kami"),
    '<div class="keretalist"><p>Tidak ada kereta</p></div>',
))
full, two, plenty, unknown = _parse_trains(html)
assert (full.price, full.departure_time, full.arrival_time) == (74000, "15:58", "00:07")
assert not full.is_available
assert two.is_available and two.seats_text == "2 seats"
assert plenty.is_available and plenty.seats_text == "Tersedia"
assert not unknown.is_available, "an unknown label must not raise an alert"

departed = Train("Parahyangan", availability="EXPIRED", seats_left="3")
assert not departed.is_available, "a departed train must not raise an alert"

provider: BaseProvider = TiketKeretaApiProvider(logging.getLogger("t"), flat("tiketkeretaapi"), 1)
assert "2 seats @ Rp74.000" in provider._format_notify([two])

NOTICE = '<title>Booking Tiket Kereta Api - Access by KAI</title><img src="/maintenance/banner.png">'
assert is_app_only_notice(NOTICE)
assert not is_app_only_notice('<div class="data-block list-kereta">BENGAWAN</div>')


async def closed_site_never_launches_a_browser() -> None:
    queue = BrowserQueue(logging.getLogger("t"))

    class Response:
        status_code = 503
        text = NOTICE

    with patch("notifier.providers.browser_queue.cffi_requests.get", return_value=Response()) as get, \
         patch.object(BrowserQueue, "_ensure_browser", side_effect=AssertionError("browser launched")):
        try:
            await queue._do_fetch("https://booking.kai.id/")
        except BookingClosedError:
            assert get.call_count == 1, "the notice is the same for every client"
        else:
            raise AssertionError("the notice must be an error, not an empty result")


asyncio.run(closed_site_never_launches_a_browser())

cfg = Config(None, None, None, [], [flat("tiketcom"), flat("tiketkeretaapi"), flat("tiketcom", "2027-01-04")])
assert has_backup_provider(cfg, cfg.flat_trains[0])
assert not has_backup_provider(cfg, cfg.flat_trains[2]), "another date is not a backup"
print("ok")
