"""Visit the Streamlit app in a real browser so Community Cloud doesn't put it to sleep.

Community Cloud puts an app to sleep after 12 hours without visitors, and a plain HTTP
request doesn't count as a visit, so this opens the app in headless Chromium.
It handles both cases:
  - asleep: the page shows a "Yes, get this app back up!" button; click it, then wait for the app
  - awake:  the app loads; wait until it has rendered, so the visit is registered
It exits with an error (and saves a screenshot) if the app never finishes loading.

Run locally:  pip install playwright && playwright install chromium
              python .github/scripts/keep_awake.py
Settings (environment variables): APP_URL, BROWSER_CHANNEL (e.g. "msedge" to use an installed Edge).
"""
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

APP_URL = os.environ.get("APP_URL", "https://uplift-modeling-00.streamlit.app/")
CHANNEL = os.environ.get("BROWSER_CHANNEL") or None
FIND_STATE_TIMEOUT = 120    # seconds to see either the wake button or the app
WAKE_UP_TIMEOUT = 360       # seconds for a sleeping app to boot after the click
STAY = 15                   # seconds to keep the session open once the app is up
WAKE_BUTTON = re.compile(r"get this app back up|wake", re.I)


def summary(line):
    """Print, and add the line to the GitHub Actions run summary when running there."""
    print(line, flush=True)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def app_ready(page):
    """True once the Streamlit app itself has rendered (Community Cloud runs it inside an iframe)."""
    for frame in page.frames:
        try:
            if frame.locator('[data-testid="stAppViewContainer"]').count():
                return True
        except Exception:
            pass   # frames can detach while the page swaps between states
    return False


def wake_button(page):
    button = page.get_by_role("button", name=WAKE_BUTTON)
    try:
        return button.first if button.count() and button.first.is_visible() else None
    except Exception:
        return None


def wait_for(check, timeout, page):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = check()
        if result:
            return result
        page.wait_for_timeout(2000)
    return None


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=CHANNEL)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        start = time.monotonic()
        page.goto(APP_URL, wait_until="domcontentloaded", timeout=90_000)

        state = wait_for(lambda: "awake" if app_ready(page) else ("asleep" if wake_button(page) else None),
                         FIND_STATE_TIMEOUT, page)

        if state == "asleep":
            summary(f"The app was asleep: clicking the wake-up button ({APP_URL})")
            wake_button(page).click()
            if not wait_for(lambda: app_ready(page), WAKE_UP_TIMEOUT, page):
                return fail(page, browser, f"Clicked wake-up, but the app didn't load within {WAKE_UP_TIMEOUT} s")
        elif state == "awake":
            summary(f"The app was already awake ({APP_URL})")
        else:
            return fail(page, browser, f"Saw neither the app nor a wake-up button within {FIND_STATE_TIMEOUT} s")

        page.wait_for_timeout(STAY * 1000)
        summary(f"App is up: loaded in {time.monotonic() - start:.0f} s")
        browser.close()
        return 0


def fail(page, browser, message):
    summary(f"FAILED: {message}")
    try:
        page.screenshot(path="keep-awake-failure.png", full_page=True)
    finally:
        browser.close()
    return 1


if __name__ == "__main__":
    sys.exit(main())
