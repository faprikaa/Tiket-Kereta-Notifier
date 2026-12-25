"""Parsers and filters, on small copies of real responses. No network."""

import logging

import pytest

from notifier.config import FlatTrainConfig
from notifier.models import Train
from notifier.providers import PROVIDERS, build_provider
from notifier.providers.bookingtogo import _parse_trains as parse_bookingtogo, search_url
from notifier.providers.tickethub import _parse_trains as parse_tickethub
from notifier.providers.tiketkai import _parse_trains as parse_tiketkai
from notifier.providers.tiketkeretaapi import _parse_trains as parse_tiketkeretaapi


def make(provider: str = "tickethub", **overrides):
    fields = dict(name="BENGAWAN", origin="LPN", destination="CKR", date="2027-01-03", interval=60, notes="",
                  max_price=0, min_departure_hour=0, max_departure_hour=0, provider_name=provider, proxy_url="")
    return build_provider(logging.getLogger("t"), FlatTrainConfig(**{**fields, **overrides}), 1)


@pytest.mark.parametrize("key", PROVIDERS)
def test_every_registered_provider_can_be_built(key):
    assert make(key).provider_key == key


def test_departed_train_is_not_available():
    # Traveloka still reports a seat count for trains that have left.
    assert not Train("Parahyangan", availability="EXPIRED", seats_left="3").is_available


def test_departure_window_applies_to_every_provider():
    provider = make(min_departure_hour=6, max_departure_hour=14)
    times = ("05:59", "06:00", "14:59", "15:00", "7:05", "")
    assert [t for t in times if provider._in_departure_window(Train("x", t))] == ["06:00", "14:59", "7:05", ""]


def test_max_price_and_message():
    provider = make(max_price=100000)
    cheap = Train("Bengawan", price=74000, availability="AVAILABLE", seats_left="2")
    pricey = Train("Bengawan", price=220000, availability="AVAILABLE", seats_left="5")
    assert provider._available([cheap, pricey]) == [cheap]
    assert "2 seats @ Rp74.000" in provider._format_notify([cheap])


def test_tiketkeretaapi():
    def card(name, klass, price, label):
        return (
            '<div class="keretalist" id="kta_1"><div class="namekta">'
            f'<div class="isinamekta"> {name} </div><span class="isikelaskta"> {klass} </span></div>'
            '<div class="isijamawal">15:58</div><div class="isijamawal">00:07</div>'
            f'<div id="isfare" class="isijamawal colorkta hargakta" style="width:100%">Rp {price}</div>'
            f'<span class="sisakta"> {label} </span></div>'
        )

    full, two, plenty, unknown = parse_tiketkeretaapi("<html>" + "".join((
        card("Bengawan (315)", "Ekonomi (Subkelas C)", "74.000", "Sisa 0 kursi"),
        card("Bengawan (315)", "Ekonomi (Subkelas C)", "74.000", "Sisa 2 kursi"),
        card("Argo Semeru (6)", "Eksekutif (Subkelas AA)", "765.000", "Tersedia"),
        card("Progo (253)", "Ekonomi (Subkelas CA)", "220.000", "Hubungi kami"),
        '<div class="keretalist"><p>Tidak ada kereta</p></div>',
    )))
    assert (full.price, full.departure_time, full.arrival_time) == (74000, "15:58", "00:07")
    assert not full.is_available
    assert two.is_available and two.seats_text == "2 seats"
    assert plenty.is_available and plenty.seats_text == "Tersedia"
    assert not unknown.is_available, "an unknown label must not raise an alert"


def test_tickethub():
    def offer(seats, available):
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


def test_tiketkai():
    seats = [{"class": c, "availability": a, "grade": g, "priceAdult": "105000"}
             for c, a, g in (("Z", 2, "K"), ("AA", "Habis", "E"), ("A", "Hubungi kami", "E"), ("AB", 0, "E"))]
    trains = parse_tiketkai([{"trainName": "PARAHYANGAN", "departureTime": "06:35", "arrivalTime": "09:42", "seats": seats}])
    assert [t.is_available for t in trains] == [True, False, False, False]
    assert (trains[0].train_class, trains[0].price, trains[0].seats_text) == ("Ekonomi (Z)", 105000, "2 seats")


def test_bookingtogo():
    page = "Harga Termurah\n\n" + "".join(
        f"{name}\n\n{klass}\n\n{label}\n\n{price}\n\n{dep}\n\nBandung (BD)\n\n{arr}\n\nGambir (GMR)\n\n3j 7m\n\nLihat Detail\n\n"
        for name, klass, label, price, dep, arr in (
            ("Pangandaran", "Eksekutif (Subclass AB)", "Tersisa 2", "IDR 175.000/Pax", "21:54", "00:56"),
            ("Parahyangan", "Eksekutif (Subclass AD)", "Tersedia", "IDR 250.000/Pax", "23:00", "02:00"),
            ("Parahyangan", "Ekonomi (Subclass Z)", "Habis Terjual", "Cek opsi di tanggal lain", "05:00", "08:08"),
            ("Parahyangan", "Ekonomi (Subclass Z)", "Hubungi kami", "IDR 105.000/Pax", "06:35", "09:42"),
        )
    )
    last, many, gone, odd = parse_bookingtogo(page)
    assert (last.name, last.train_class, last.price) == ("Pangandaran", "Eksekutif (AB)", 175000)
    assert (last.departure_time, last.arrival_time, last.seats_text) == ("21:54", "00:56", "2 seats")
    assert many.is_available and many.seats_text == "Tersedia"
    assert not gone.is_available and gone.price == 0
    assert not odd.is_available, "an unknown label must not raise an alert"
    assert parse_bookingtogo("Harga Termurah\n\nPencarian Tidak Ditemukan\n") == []
    assert "origin_code=BD" in search_url("BD", "GMR", "2026-12-26")
