#!/usr/bin/env python3
"""Offline check for the HTML/JSON parsers, the booking.kai.id notice and provider fallback.

    .venv/bin/python scripts/test_providers_offline.py
"""
import asyncio
import logging
import pathlib
import sys
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from notifier.app import _build_provider, has_backup_provider
from notifier.config import VALID_PROVIDERS, Config, FlatTrainConfig
from notifier.models import Train
from notifier.providers.base import BaseProvider
from notifier.providers.bookingkai_parse import is_app_only_notice
from notifier.providers.bookingtogo import _parse_trains as parse_bookingtogo, search_url
from notifier.providers.browser_queue import BookingClosedError, BrowserQueue
from notifier.providers.tickethub import _parse_trains as parse_tickethub
from notifier.providers.tiketkai import _parse_trains as parse_tiketkai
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


def offer(seats: int | None, available: bool) -> dict:
    return {
        "trainName": "PARAHYANGAN PRIORITY", "trainNumber": "138P", "classType": "Eksekutif", "subClass": "AA",
        "departureAt": "2026-12-26T07:35:00+07:00", "arrivalAt": "2026-12-26T10:45:00+07:00",
        "seatsRemaining": seats, "available": available,
        "totalFare": 465000, "serviceFee": 7500, "hubFee": {"amount": 7500},
    }


few, sold_out, uncounted = parse_tickethub([offer(6, True), offer(0, False), offer(None, True)])
assert (few.name, few.train_class) == ("Parahyangan Priority (138P)", "Eksekutif (AA)")
assert (few.departure_time, few.arrival_time) == ("07:35", "10:45")
assert few.price == 450000, "TicketHub fees must not count towards max_price"
assert few.is_available and few.seats_text == "6 seats"
assert not sold_out.is_available
assert uncounted.is_available and uncounted.seats_text == "Tersedia"

SEATS = [{"class": c, "availability": a, "grade": g, "priceAdult": "105000"}
         for c, a, g in (("Z", 2, "K"), ("AA", "Habis", "E"), ("A", "Hubungi kami", "E"), ("AB", 0, "E"))]
kai = parse_tiketkai([{"trainName": "PARAHYANGAN", "departureTime": "06:35", "arrivalTime": "09:42", "seats": SEATS}])
assert [t.is_available for t in kai] == [True, False, False, False]
assert (kai[0].train_class, kai[0].price, kai[0].seats_text) == ("Ekonomi (Z)", 105000, "2 seats")

PAGE = "Harga Termurah\n\n" + "".join(
    f"{name}\n\n{klass}\n\n{label}\n\n{price}\n\n{dep}\n\nBandung (BD)\n\n{arr}\n\nGambir (GMR)\n\n3j 7m\n\nLihat Detail\n\n"
    for name, klass, label, price, dep, arr in (
        ("Pangandaran", "Eksekutif (Subclass AB)", "Tersisa 2", "IDR 175.000/Pax", "21:54", "00:56"),
        ("Parahyangan", "Eksekutif (Subclass AD)", "Tersedia", "IDR 250.000/Pax", "23:00", "02:00"),
        ("Parahyangan", "Ekonomi (Subclass Z)", "Habis Terjual", "Cek opsi di tanggal lain", "05:00", "08:08"),
        ("Parahyangan", "Ekonomi (Subclass Z)", "Hubungi kami", "IDR 105.000/Pax", "06:35", "09:42"),
    )
)
last, many, gone, odd = parse_bookingtogo(PAGE)
assert (last.name, last.train_class, last.price) == ("Pangandaran", "Eksekutif (AB)", 175000)
assert (last.departure_time, last.arrival_time, last.seats_text) == ("21:54", "00:56", "2 seats")
assert many.is_available and many.seats_text == "Tersedia"
assert not gone.is_available and gone.price == 0
assert not odd.is_available, "an unknown label must not raise an alert"
assert parse_bookingtogo("Harga Termurah\n\nPencarian Tidak Ditemukan\n") == []
assert "origin_code=BD" in search_url("BD", "GMR", "2026-12-26")

departed = Train("Parahyangan", availability="EXPIRED", seats_left="3")
assert not departed.is_available, "a departed train must not raise an alert"

provider: BaseProvider = TiketKeretaApiProvider(logging.getLogger("t"), flat("tiketkeretaapi"), 1)
assert "2 seats @ Rp74.000" in provider._format_notify([two])

for key in VALID_PROVIDERS - {"bookingkai"}:
    assert _build_provider(logging.getLogger("t"), flat(key), 1, None).provider_key == key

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
