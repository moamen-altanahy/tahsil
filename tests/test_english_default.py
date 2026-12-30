"""The interface opens in English, and Arabic stays one click away.

The owner's rule: every app opens in the language companies and clients judge it in. Arabic is
not removed, it is the switch, and the page has to be whole in both directions: English left to
right with no Arabic left behind, and Arabic right to left with the Arabic text intact.
"""
import os
import re

import pytest

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:3000").rstrip("/")
ARABIC = re.compile(r"[\u0600-\u06FF]")

sync_api = pytest.importorskip(
    "playwright.sync_api", reason="the browser suite needs the playwright package"
)

pytestmark = pytest.mark.browser

# Every Arabic text a visitor can see in English mode, read from the live document.
VISIBLE_ARABIC = """
() => {
  const out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const t = n.nodeValue;
    if (!t || !/[\\u0600-\\u06FF]/.test(t) || !t.trim()) continue;
    const el = n.parentElement;
    if (!el || el.closest('script,style')) continue;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden') continue;
    out.push(t.trim());
  }
  for (const el of document.body.querySelectorAll('[placeholder],[title],[aria-label],[data-lbl]')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    for (const a of ['placeholder', 'title', 'aria-label', 'data-lbl']) {
      const v = el.getAttribute(a);
      if (v && /[\\u0600-\\u06FF]/.test(v)) out.push('@' + a + ': ' + v);
    }
  }
  return out;
}
"""


# The same walk, but a value the book carries (a customer's name, an area, a note) is marked
# data-raw and is never rewritten, so it is not counted as Arabic left behind by the interface.
BOOK_ARABIC = """
() => {
  const out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const t = n.nodeValue;
    if (!t || !/[\u0600-\u06FF]/.test(t) || !t.trim()) continue;
    const el = n.parentElement;
    if (!el || el.closest('script,style,[data-raw]')) continue;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden') continue;
    out.push(t.trim());
  }
  return out;
}
"""


@pytest.fixture(scope="module")
def browser_page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(base_url=BASE)
        pg = context.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.failures = errors
        yield pg
        browser.close()


def test_the_page_opens_in_english_left_to_right(browser_page):
    browser_page.goto("/", wait_until="domcontentloaded")
    browser_page.wait_for_selector("h1", state="visible", timeout=20000)
    assert browser_page.evaluate("() => document.documentElement.lang") == "en"
    assert browser_page.evaluate("() => document.documentElement.dir") == "ltr"
    assert "Tahsil" in browser_page.title()


def test_the_english_page_carries_no_arabic_but_the_switch(browser_page):
    browser_page.goto("/", wait_until="domcontentloaded")
    browser_page.wait_for_selector("h1", state="visible", timeout=20000)
    browser_page.wait_for_timeout(900)
    left = [t for t in browser_page.evaluate(VISIBLE_ARABIC) if "العربية" not in t]
    assert left == [], f"Arabic left on the English page: {left}"
    assert browser_page.locator("#btn-lang").is_visible()


def test_the_switch_gives_the_whole_interface_back_in_arabic(browser_page):
    browser_page.goto("/?lang=ar", wait_until="domcontentloaded")
    browser_page.wait_for_selector("h1", state="visible", timeout=20000)
    browser_page.wait_for_timeout(900)
    assert browser_page.evaluate("() => document.documentElement.lang") == "ar"
    assert browser_page.evaluate("() => document.documentElement.dir") == "rtl"
    assert browser_page.locator("#btn-lang").text_content().strip() == "English"
    assert ARABIC.search(browser_page.locator("h1").first.text_content() or ""), "the Arabic heading is gone"


def test_the_switch_itself_moves_between_the_two_languages(browser_page):
    browser_page.goto("/?lang=en", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#btn-lang", state="visible", timeout=20000)
    assert browser_page.locator("#btn-lang").text_content().strip() == "العربية"
    browser_page.click("#btn-lang")
    browser_page.wait_for_timeout(1200)
    assert browser_page.evaluate("() => document.documentElement.dir") == "rtl"
    browser_page.click("#btn-lang")
    browser_page.wait_for_timeout(1200)
    assert browser_page.evaluate("() => document.documentElement.dir") == "ltr"


def test_the_served_page_declares_english_and_keeps_the_arabic_switch():
    from pathlib import Path

    html = Path(__file__).resolve().parents[1] / "app" / "ui.py"
    text = html.read_text(encoding="utf-8")
    assert text.count('<html lang="en" dir="ltr">') == 2, "both the app and the tour page open in English"
    assert 'btn-lang' in text 
    # The dictionary is the only place Arabic UI text is translated, whole phrases at a time.
    assert '"تسجيل الدخول": "Sign in"' in text
    assert "trFlat" in text
    # A cell that carries what the books say is never translated.
    assert "data-raw" in text


def test_the_trial_session_carries_no_arabic_but_the_book(browser_page):
    """The visitor's own flow, in English: the route, a customer, and the manager summary.

    What the book says (a customer's name, an area, a note a collector typed) stays as it was
    written; the interface around it is English, including the words a figure is composed with.
    """
    browser_page.goto("/demo", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#view-route", state="visible", timeout=20000)
    browser_page.wait_for_timeout(1800)
    left = [t for t in browser_page.evaluate(BOOK_ARABIC) if "العربية" not in t]
    assert left == [], f"Arabic left on the English route: {left}"

    browser_page.locator("#view-route .customer").first.click()
    browser_page.wait_for_selector("#view-customer", state="visible", timeout=20000)
    browser_page.wait_for_timeout(1200)
    left = [t for t in browser_page.evaluate(BOOK_ARABIC) if "العربية" not in t]
    assert left == [], f"Arabic left on the English customer screen: {left}"

    browser_page.evaluate("go('summary')")
    browser_page.wait_for_timeout(1800)
    left = [t for t in browser_page.evaluate(BOOK_ARABIC) if "العربية" not in t]
    assert left == [], f"Arabic left on the English summary: {left}"
    assert "Trial session" in browser_page.inner_text("#trialbar")
