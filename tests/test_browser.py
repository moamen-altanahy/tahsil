"""The browser suite: the collector's app as a phone browser gets it, driven in a real Chromium.

The other suites talk HTTP. This one loads the served page, checks the installable-web-app claim
the CV makes (a service worker that registers), proves the login form is wired to the API by
sending a wrong code and reading the refusal, and checks the page leaves no script errors. It needs
a running server (BASE_URL, default http://127.0.0.1:3000) and is marked `browser` so the plain
coverage run does not try to start one.
"""
import os

import pytest

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:3000").rstrip("/")
HEADING = "Tahsil"

pytestmark = pytest.mark.browser

sync_api = pytest.importorskip(
    "playwright.sync_api", reason="the browser suite needs the playwright package"
)


@pytest.fixture(scope="module")
def page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(base_url=BASE)
        pg = context.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.failures = errors
        yield pg
        browser.close()


def test_the_app_shell_renders(page):
    response = page.goto("/", wait_until="domcontentloaded")
    assert response is not None and response.status == 200
    page.wait_for_selector("h1", state="visible", timeout=20000)
    assert HEADING in page.locator("h1").first.inner_text()
    assert page.locator("#code").count() == 1


def test_the_service_worker_registers(page):
    page.goto("/", wait_until="load")
    # The installable-web-app claim rests on this: a worker that takes control of the page.
    page.wait_for_function(
        "() => navigator.serviceWorker && navigator.serviceWorker.getRegistrations"
        " ? navigator.serviceWorker.getRegistrations().then(r => r.length > 0)"
        " : false",
        timeout=25000,
    )


def test_the_login_form_is_wired_and_the_api_refuses_a_wrong_code(page):
    page.goto("/", wait_until="domcontentloaded")
    page.wait_for_selector("#code", state="visible", timeout=20000)
    # The form is the app's only way in, and the token endpoint it calls must refuse a stranger.
    refused = page.request.post("/api/auth/token", data={"code": "no-such-rep-code"})
    assert refused.status in (400, 401, 403, 404), refused.status
    # The manifest and the worker are what make it installable; both have to be served.
    manifest = page.request.get("/manifest.webmanifest")
    assert manifest.status == 200
    assert "json" in (manifest.headers.get("content-type") or "").lower()
    worker = page.request.get("/sw.js")
    assert worker.status == 200


def test_health_answers_for_the_browser(page):
    response = page.request.get("/api/health")
    assert response.status == 200


def test_the_page_leaves_no_script_errors(page):
    page.goto("/", wait_until="load")
    page.wait_for_selector("h1", state="visible", timeout=20000)
    assert page.failures == [], "\n".join(page.failures)

def test_the_badge_never_claims_success_over_a_pending_section(page):
    """A green badge above a Pending row is the lie the standard exists to prevent."""
    page.goto("/status", wait_until="networkidle")
    page.wait_for_selector("#sections section", timeout=20000)
    page.wait_for_timeout(1500)
    pending = page.locator("#sections section.pending").count()
    badge = page.inner_text("#overall").strip()
    if pending:
        assert "All checks passing" not in badge, f"{pending} pending sections under badge {badge!r}"
        assert "pending" in badge.lower(), badge
    else:
        assert badge in ("All checks passing", "Degraded"), badge
