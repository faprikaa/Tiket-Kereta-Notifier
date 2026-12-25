"""Real challenge pages must be caught, but a normal result page carrying
Cloudflare's passive jsd script must not: that false positive once hid a working
fetch behind "BLOCKED"."""

import pytest

from notifier.providers.bookingkai_parse import is_cloudflare_challenge

REAL_PAGE_WITH_JSD = (
    '<html lang="id"><head><title>PT Kereta Api Indonesia -\n Reservasi Tiket\n</title>'
    '<script src="/cdn-cgi/challenge-platform/h/b/scripts/jsd/main.js"></script></head>'
    '<body><div class="data-block list-kereta">BOGOWONTO</div></body></html>'
)


def test_real_page_with_jsd_script_is_not_blocked():
    assert not is_cloudflare_challenge(REAL_PAGE_WITH_JSD)


@pytest.mark.parametrize("html", [
    "<html><title>Just a moment...</title>",
    "<html>window._cf_chl_opt={}</html>",
    '<html class="cf-browser-verification">',
    "<html><title>Attention Required! | Cloudflare</title>",
    '<div class="cf-error-details">Sorry, you have been blocked</div>',
])
def test_challenge_pages_are_blocked(html):
    assert is_cloudflare_challenge(html)
