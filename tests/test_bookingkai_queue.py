"""BookingKAI fetch order: curl_cffi first, a browser only when that fails."""

import asyncio
import logging
import time
from unittest.mock import patch

import pytest

from notifier.models import Train
from notifier.providers import browser_queue as bq
from notifier.providers.bookingkai_parse import is_app_only_notice
from notifier.providers.browser_queue import IMPERSONATE_POOL, BookingClosedError, BrowserQueue

URL = "https://booking.kai.id/?origination=LPN"
TRAIN = Train("BOGOWONTO", "08:15", "15:16", "EKO (CC)", 360000, "AVAILABLE", "1")
NOTICE = '<title>Booking Tiket Kereta Api - Access by KAI</title><img src="/maintenance/banner.png">'


def make_queue(curl, browser):
    q, calls = BrowserQueue(logging.getLogger("t")), []

    def fetch_curl(url):
        calls.append("curl")
        return curl()

    async def fetch_browser(url):
        calls.append("browser")
        return browser()

    q._fetch_via_curl, q._fetch_via_browser = fetch_curl, fetch_browser
    return q, calls


def blocked():
    raise RuntimeError("blocked by Cloudflare challenge or CAPTCHA")


def test_browser_is_not_launched_when_curl_works():
    q, calls = make_queue(lambda: ([TRAIN], "chrome124"), lambda: [])
    assert asyncio.run(q._do_fetch(URL)) == ([TRAIN], "chrome124")
    assert calls == ["curl"]


def test_browser_takes_over_when_curl_fails():
    q, calls = make_queue(blocked, lambda: [TRAIN])
    assert asyncio.run(q._do_fetch(URL)) == ([TRAIN], "firefox")
    assert calls == ["curl", "browser"]
    assert q._next_challenge_retry == 0.0


def test_challenge_on_both_stages_starts_a_backoff():
    q, calls = make_queue(blocked, blocked)
    with pytest.raises(RuntimeError):
        asyncio.run(q._do_fetch(URL))
    assert calls == ["curl", "browser"] and q._challenge_failures == 1

    calls.clear()
    with pytest.raises(RuntimeError, match="backoff active"):
        asyncio.run(q._do_fetch(URL))
    assert calls == []


def test_every_impersonation_target_is_tried_before_giving_up():
    # edge101 and safari15_5 both got a hard 403 from booking.kai.id.
    assert IMPERSONATE_POOL and not {"edge101", "safari15_5"} & set(IMPERSONATE_POOL)

    def only_chrome124(url, target):
        if target != "chrome124":
            raise RuntimeError("HTTP 403")
        return [TRAIN]

    q = BrowserQueue(logging.getLogger("t"))
    q._curl_once = only_chrome124
    assert q._fetch_via_curl(URL) == ([TRAIN], "chrome124")

    q._curl_once = lambda url, target: blocked()
    with pytest.raises(RuntimeError, match="all impersonation targets failed"):
        q._fetch_via_curl(URL)


def test_idle_browser_is_closed_but_a_recent_one_is_kept():
    class Browser:
        closed = False

        async def __aexit__(self, *exc):
            self.closed = True

    q, _ = make_queue(lambda: ([TRAIN], "chrome124"), lambda: [])
    q._camoufox_cm = browser = Browser()
    q._browser_last_used = time.time()
    asyncio.run(q._do_fetch(URL))
    assert not browser.closed

    q._browser_last_used = time.time() - bq.BROWSER_IDLE_TIMEOUT - 1
    asyncio.run(q._do_fetch(URL))
    assert browser.closed and q._camoufox_cm is None and q._page is None


def test_closed_site_is_an_error_and_never_launches_a_browser():
    assert is_app_only_notice(NOTICE)
    assert not is_app_only_notice('<div class="data-block list-kereta">BENGAWAN</div>')

    class Response:
        status_code = 503
        text = NOTICE

    queue = BrowserQueue(logging.getLogger("t"))
    with patch("notifier.providers.browser_queue.cffi_requests.get", return_value=Response()) as get, \
         patch.object(BrowserQueue, "_ensure_browser", side_effect=AssertionError("browser launched")):
        with pytest.raises(BookingClosedError):
            asyncio.run(queue._do_fetch("https://booking.kai.id/"))
    assert get.call_count == 1, "the notice is the same for every client"
