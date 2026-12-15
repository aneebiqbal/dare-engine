"""The authentication lifecycle, asserted in the real browser.

Regression target: a client-side sign-in used to leave the root layout holding
the signed-out user, so the sidebar and topbar never mounted even though the
page had navigated. Every test here fails if the shell does not reflect the
session *without* a manual reload.
"""
import uuid
from urllib.parse import urlparse

import pytest
from playwright.sync_api import sync_playwright

from helpers import WEB, make_admin

SIDEBAR = '[aria-label="Sidebar"]'


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        yield p.chromium.launch()


def _dismiss_tour(page):
    try:
        page.locator('[role="dialog"][aria-modal="true"]').first.wait_for(timeout=3000)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
    except Exception:
        pass


def _dev_sign_in(page, name="Alice"):
    page.goto(f"{WEB}/signin", wait_until="networkidle")
    page.click(f'[data-testid="signin-{name.lower()}"]')
    page.wait_for_selector(SIDEBAR, timeout=120000)
    _dismiss_tour(page)


def test_client_side_sign_in_mounts_the_shell_without_a_reload(browser):
    page = browser.new_page()
    _dev_sign_in(page)
    # The URL changed and the shell mounted as part of the same navigation.
    assert urlparse(page.url).path == "/"
    assert page.locator(SIDEBAR).is_visible()
    assert page.locator('[data-tour="account-menu"]').first.is_visible()
    page.close()


def test_reload_keeps_the_session_and_the_shell(browser):
    page = browser.new_page()
    _dev_sign_in(page)
    page.reload(wait_until="networkidle")
    page.wait_for_selector(SIDEBAR, timeout=120000)
    assert page.locator(SIDEBAR).is_visible()
    page.close()


def test_sign_out_removes_the_shell(browser):
    page = browser.new_page()
    _dev_sign_in(page)
    page.click('[data-tour="account-menu"]')
    page.get_by_role("menuitem", name="Sign out", exact=True).click()
    page.wait_for_url("**/signin", timeout=120000)
    assert page.locator(SIDEBAR).count() == 0
    page.close()


def test_deep_link_while_signed_out_never_shows_authenticated_chrome(browser):
    page = browser.new_page()
    page.goto(f"{WEB}/channels", wait_until="networkidle")
    page.wait_for_url("**/signin", timeout=120000)
    assert page.locator(SIDEBAR).count() == 0
    page.close()


def test_sign_up_mounts_the_shell(browser):
    invite = make_admin().post("/admin/invites", {"email": ""})
    email = f"newcreator-{uuid.uuid4().hex[:8]}@example.com"
    page = browser.new_page()
    page.goto(f"{WEB}/signup", wait_until="networkidle")
    page.fill('[data-testid="invite-code"]', invite["code"])
    page.fill('[data-testid="email"]', email)
    page.fill('[data-testid="display-name"]', "New Creator")
    page.fill('[data-testid="password"]', "creator-password-123")
    page.click('[data-testid="signup-submit"]')
    page.wait_for_selector(SIDEBAR, timeout=120000)
    assert page.locator(SIDEBAR).is_visible()
    page.close()
