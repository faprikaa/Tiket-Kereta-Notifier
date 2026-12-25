"""Open and close Camoufox once, to prove that ./setup.sh --browser or the Docker image works."""

from camoufox.sync_api import Camoufox

with Camoufox(headless=True) as browser:
    print("Browser OK:", browser.new_page().evaluate("navigator.userAgent"))
