"""Browser certification of the creator's four destinations (Mission 032.1 §3).

This replaces the retired suite that drove the pre-Mission-027 product
(`/today`, `/live`, `/remote`, `/admin/pool`, `/welcome`). It certifies what the
product is now: Discover `/`, Create `/create`, Library, Settings, with real
authentication, active nav state, deep links and browser history.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import pytest
from playwright.sync_api import sync_playwright

from helpers import WEB

SIZES = [("phone", 390, 844), ("desktop", 1280, 900)]

# (path, nav href, expected heading text)
DESTINATIONS = [
    ("/", "/", "What is worth making today"),
    ("/create", "/create", "What are we making today?"),
    ("/library", "/library", "Everything you are making"),
    ("/settings", "/settings", "Settings"),
]


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        yield p.chromium.launch()


def _size(name):
    return next(s for s in SIZES if s[0] == name)


def _sign_in(page, name: str = "Alice"):
    page.goto(f"{WEB}/signin", wait_until="networkidle")
    page.click(f'[data-testid="signin-{name.lower()}"]')
    page.wait_for_selector('a[href="/"][aria-current="page"]', state="attached", timeout=30000)


@pytest.mark.parametrize("size", ["phone", "desktop"])
def test_public_pages(browser, size):
    _, width, height = _size(size)
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    try:
        page.goto(f"{WEB}/landing", wait_until="networkidle")
        page.wait_for_selector("h1[aria-label='Never run out of great video ideas.']", timeout=15000)
        page.goto(f"{WEB}/signin", wait_until="networkidle")
        page.wait_for_selector("text=Sign in to Clipdesk", timeout=15000)
        for path, text in [("/terms", "Terms of service"), ("/privacy", "Privacy policy")]:
            page.goto(f"{WEB}{path}", wait_until="networkidle")
            page.wait_for_selector(f"text={text}", timeout=15000)
    finally:
        context.close()


@pytest.mark.parametrize("size", ["phone", "desktop"])
def test_sign_in_lands_on_discover(browser, size):
    _, width, height = _size(size)
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    try:
        _sign_in(page)
        assert urlsplit(page.url).path == "/"
        assert page.locator('a[href="/"][aria-current="page"]').count() == 1
    finally:
        context.close()


@pytest.mark.parametrize("size", ["phone", "desktop"])
@pytest.mark.parametrize(("path", "href", "heading"), DESTINATIONS)
def test_destination_navigation(browser, size, path, href, heading):
    _, width, height = _size(size)
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    try:
        _sign_in(page)
        page.goto(f"{WEB}{path}", wait_until="networkidle")
        page.wait_for_selector(f"h1:has-text('{heading}')", timeout=15000)
        # The nav row for this destination is the active one.
        assert page.locator(f'a[href="{href}"][aria-current="page"]').count() == 1
        # Exactly one primary destination is active at a time.
        assert page.locator('a[aria-current="page"]').count() == 1
    finally:
        context.close()


@pytest.mark.parametrize("size", ["desktop"])
def test_deep_link_and_history(browser, size):
    _, width, height = _size(size)
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    try:
        _sign_in(page)
        # Deep link straight to a destination.
        page.goto(f"{WEB}/library", wait_until="networkidle")
        page.wait_for_selector("h1:has-text('Everything you are making')", timeout=15000)
        # Click a nav row, then use browser history to go back and forward.
        page.click('a[href="/create"]')
        page.wait_for_selector("h1:has-text('What are we making today?')", timeout=15000)
        page.go_back()
        page.wait_for_selector("h1:has-text('Everything you are making')", timeout=15000)
        page.go_forward()
        page.wait_for_selector("h1:has-text('What are we making today?')", timeout=15000)
    finally:
        context.close()


def test_create_workspace_offers_four_paths(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    try:
        _sign_in(page)
        page.goto(f"{WEB}/create", wait_until="networkidle")
        for label in ("Record something", "Import footage", "Start with an idea", "Explore daily ideas"):
            page.wait_for_selector(f'button:has-text("{label}")', timeout=15000)
        # Explore daily ideas is a real navigation, not a dead card.
        page.click('button:has-text("Explore daily ideas")')
        page.wait_for_selector('a[href="/"][aria-current="page"]', timeout=15000)
    finally:
        context.close()
