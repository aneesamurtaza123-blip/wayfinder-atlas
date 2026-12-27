"""
measure.py - opens one website with Playwright and applies the rules in rules.py.
"""
import os
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

import rules


def launch_browser(p):
    """Use Playwright's Chromium; if it is not installed, fall back to installed Chrome or Edge."""
    errors = []
    for kwargs in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            if os.environ.get("PUBLIC_MODE") == "1":   # small cloud server: save memory
                kwargs["args"] = ["--disable-dev-shm-usage", "--disable-gpu", "--no-zygote", "--single-process",
                                  "--renderer-process-limit=1", "--disable-extensions", "--disable-background-networking",
                                  "--disable-features=site-per-process,TranslateUI", "--js-flags=--max-old-space-size=192"]
            return p.chromium.launch(headless=True, **kwargs)
        except Exception as e:  # noqa: BLE001
            errors.append(str(e).splitlines()[0])
    raise RuntimeError("No browser found. Run: python -m playwright install chromium. " + " | ".join(errors))


class Logger:
    def __init__(self, path: Path):
        self.path = path
        self.lines = []

    def __call__(self, msg: str):
        line = f"{time.strftime('%H:%M:%S')}  {msg}"
        self.lines.append(line)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


COOKIE_CLICK_JS = r"""
(words) => {
  const els = [...document.querySelectorAll('button, [role=button], a, input[type=button], input[type=submit]')];
  for (const w of words) {
    for (const el of els) {
      const t = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().toLowerCase();
      const r = el.getBoundingClientRect();
      if (t && t.length < 40 && (t === w || t.startsWith(w)) && r.width > 0 && r.height > 0) { el.click(); return t; }
    }
  }
  return null;
}
"""


def accept_cookies(page, log):
    """Click a consent button (main page first, then consent iframes), at most ~15 seconds in total."""
    deadline = time.time() + 15
    clicked = False
    frames = [page.main_frame] + [f for f in page.frames if f != page.main_frame][:12]
    for frame in frames:
        if time.time() > deadline:
            log("cookie banner: time limit reached")
            break
        try:
            hit = frame.evaluate(COOKIE_CLICK_JS, rules.COOKIE_BUTTON_TEXTS)
        except Exception:  # noqa: BLE001
            continue
        if hit:
            log(f"cookie banner: clicked '{hit}'")
            clicked = True
            break
    try:
        page.evaluate(rules.COOKIE_REMOVE_JS)
    except Exception:  # noqa: BLE001
        pass
    if not clicked:
        log("cookie banner: no button found (overlays removed if present)")
    page.wait_for_timeout(800)


def open_page(page, url, log):
    page.goto(url, wait_until="domcontentloaded", timeout=rules.PAGE_TIMEOUT_MS)
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except PWTimeout:
        pass
    page.wait_for_timeout(rules.SETTLE_MS)
    log("page loaded")
    accept_cookies(page, log)


def scroll_to_bottom(page):
    last = 0
    for _ in range(40):
        h = page.evaluate("document.documentElement.scrollHeight")
        page.evaluate(f"window.scrollTo(0, {h})")
        page.wait_for_timeout(250)
        if h == last:
            break
        last = h
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)
    return page.evaluate("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)")


def open_hidden_menu(page, log):
    """M2 for hidden menus: click the menu button, count the items that appear, close it again."""
    pattern = re.compile("|".join(re.escape(w) for w in rules.MENU_BUTTON_WORDS) + "|☰", re.I)
    candidates = [page.get_by_role("button", name=pattern), page.locator("[aria-label]").filter(has_text=pattern),
                  page.locator("[aria-label*=menu i], [aria-label*=menü i], [class*=hamburger i], [class*=burger i]")]
    for loc in candidates:
        try:
            n = loc.count()
            for i in range(min(n, 3)):
                b = loc.nth(i)
                if not b.is_visible():
                    continue
                b.click(timeout=2000)
                page.wait_for_timeout(1200)
                m = page.evaluate(rules.MENU_JS, [rules.SCREEN_HEIGHT * 3, rules.MENU_BUTTON_WORDS])
                if len(m["items"]) >= rules.HIDDEN_MENU_MIN_VISIBLE:
                    log(f"M2: opened hidden menu -> {len(m['items'])} items")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(400)
                    return m["items"]
        except Exception:  # noqa: BLE001
            continue
    log("M2: hidden menu could not be opened automatically")
    return None


def menu_depth(context, menu_items, home_host, log):
    """M1 - see rules.py for the rule."""
    best = None
    tried = 0
    for item in menu_items:
        href = item.get("href", "")
        if not href.startswith("http") or not urlparse(href).hostname.replace("www.", "").endswith(home_host):
            continue
        tried += 1
        if tried > rules.MENU_DEPTH_MAX_ITEMS:
            break
        p = context.new_page()
        try:
            p.goto(href, wait_until="domcontentloaded", timeout=rules.PAGE_TIMEOUT_MS)
            p.wait_for_timeout(1500)
            arts = p.evaluate(rules.ARTICLE_LINKS_JS, rules.HEADLINE_MIN_CHARS)
            if arts:
                depth = 2
            else:
                subs = p.evaluate("""() => [...document.querySelectorAll('nav a, [class*=sub] a')].map(a=>a.href).filter(h=>h.startsWith('http')).slice(0,3)""")
                depth = None
                for s in subs:
                    p.goto(s, wait_until="domcontentloaded", timeout=rules.PAGE_TIMEOUT_MS)
                    p.wait_for_timeout(1000)
                    if p.evaluate(rules.ARTICLE_LINKS_JS, rules.HEADLINE_MIN_CHARS):
                        depth = 3
                        break
            log(f"M1: menu item '{item.get('text','')[:30]}' -> depth {depth}")
            if depth and (best is None or depth < best):
                best = depth
        except Exception as e:  # noqa: BLE001
            log(f"M1: could not open '{href}': {str(e).splitlines()[0]}")
        finally:
            p.close()
        if best == 2:
            break
    return best


def check_articles(context, article_urls, log):
    """M4 breadcrumbs and M7 byline/date on up to 3 article pages."""
    bc = by = dt = 0
    checked = 0
    for url in article_urls[: rules.ARTICLES_TO_CHECK * 2]:
        if checked >= rules.ARTICLES_TO_CHECK:
            break
        p = context.new_page()
        try:
            p.goto(url, wait_until="domcontentloaded", timeout=rules.PAGE_TIMEOUT_MS)
            p.wait_for_timeout(1500)
            has_bc = p.evaluate(rules.BREADCRUMB_JS)
            tr = p.evaluate(rules.ARTICLE_TRUST_JS)
            bc += bool(has_bc); by += bool(tr["byline"]); dt += bool(tr["date"])
            checked += 1
            log(f"article {checked}: breadcrumbs={has_bc}, byline={tr['byline']}, date={tr['date']}  ({url[:80]})")
        except Exception as e:  # noqa: BLE001
            log(f"article could not be opened: {str(e).splitlines()[0]}")
        finally:
            p.close()
    return checked, bc, by, dt


LIGHT_BLOCK = ("image", "media", "font")
AD_HOSTS = ("doubleclick", "googlesyndication", "googletagmanager", "google-analytics", "adservice", "taboola",
            "outbrain", "criteo", "scorecardresearch", "facebook.net", "hotjar", "chartbeat", "amazon-adsystem",
            "adnxs", "pubmatic", "rubiconproject", "teads", "youtube.com", "ytimg", "jwplayer", "brightcove")


def lighten(context, home_host):
    """Online version only (512 MB server): skip images, video, web fonts and ad/tracking scripts.
    The measures read the page structure, so they stay the same; screenshots show no photos."""
    def route(r):
        req = r.request
        h = urlparse(req.url).hostname or ""
        if req.resource_type in LIGHT_BLOCK or any(a in h for a in AD_HOSTS):
            return r.abort()
        return r.continue_()
    context.route("**/*", route)


def measure_site(code: str, country: str, url: str, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    log = Logger(out_dir / "log.txt")
    (out_dir / "log.txt").write_text("", encoding="utf-8")
    log(f"start {code} {country} {url}")
    row = {"code": code, "country": country, "url": url, "status": "ok", "error": ""}
    with sync_playwright() as p:
        browser = launch_browser(p)
        context = browser.new_context(viewport=rules.VIEWPORT, locale="en-US",
                                      user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")
        if os.environ.get("PUBLIC_MODE") == "1":
            lighten(context, urlparse(url).hostname or "")
        page = context.new_page()
        try:
            open_page(page, url, log)
            page.screenshot(path=str(out_dir / "first_screen.png"))
            log("saved first-screen screenshot")

            menu = page.evaluate(rules.MENU_JS, [rules.MENU_TOP_ZONE_PX, rules.MENU_BUTTON_WORDS])
            items = menu["items"]
            row["M2b_menu_hidden"] = rules.menu_is_hidden(len(items), menu["hasMenuButton"])
            if row["M2b_menu_hidden"]:
                items = open_hidden_menu(page, log) or items
            row["M2_menu_items"] = len(items)
            log(f"M2: {len(items)} top-level menu items; menu button={menu['hasMenuButton']} -> hidden={row['M2b_menu_hidden']}")

            s = page.evaluate(rules.SEARCH_JS)
            row["M3_search_position"] = s["position"]
            row["M3b_search_visible"] = s["fieldVisible"]
            log(f"M3: search position={s['position']}, field visible={s['fieldVisible']}")

            h = page.evaluate(rules.HEADLINES_JS, rules.HEADLINE_MIN_CHARS)
            row["M5_headlines_first_screen"] = h["headlines"]
            log(f"M5: {h['headlines']} headlines on first screen")

            height = scroll_to_bottom(page)
            row["M6_page_length_screens"] = rules.page_length_screens(height)
            log(f"M6: page height {height}px = {row['M6_page_length_screens']} screens")

            h2 = page.evaluate(rules.HEADLINES_JS, rules.HEADLINE_MIN_CHARS)
            row["M5b_total_links"] = h2["links"]
            log(f"M5b: {h2['links']} distinct links")

            page.screenshot(path=str(out_dir / "full_page.png"), full_page=True)
            (out_dir / "page.html").write_text(page.content(), encoding="utf-8")
            log("saved full-page screenshot and HTML")

            home_host = urlparse(page.url).hostname.replace("www.", "")
            trust = page.evaluate(rules.TRUST_HOME_JS, [rules.ABOUT_WORDS, rules.CONTACT_WORDS])
            articles = page.evaluate(rules.ARTICLE_LINKS_JS, rules.HEADLINE_MIN_CHARS)
            log(f"found {len(articles)} article links")

            row["M1_menu_depth"] = menu_depth(context, items, home_host, log) if items else None

            n, bc, by, dt = check_articles(context, articles, log)
            row["articles_checked"] = n
            row["M4_breadcrumbs"] = (bc >= rules.BREADCRUMB_MIN_ARTICLES) if n else None
            byline_ok = by >= rules.TRUST_ARTICLE_MIN
            date_ok = dt >= rules.TRUST_ARTICLE_MIN
            row["M7_trust_cues"] = int(trust["about"]) + int(trust["contact"]) + int(byline_ok) + int(date_ok)
            row["M7_footer_trust_links"] = int(trust["about"]) + int(trust["contact"])
            row["M7_detail"] = f"about={trust['about']}, contact={trust['contact']}, byline={byline_ok}, date={date_ok}"
            log(f"M4: breadcrumbs={row['M4_breadcrumbs']}; M7: {row['M7_trust_cues']} ({row['M7_detail']})")
        except Exception as e:  # noqa: BLE001
            row["status"] = "failed"
            row["error"] = str(e).splitlines()[0][:300]
            log(f"FAILED: {row['error']}")
        finally:
            browser.close()
    (out_dir / "result.json").write_text(json.dumps(row, indent=2, default=str), encoding="utf-8")
    log("done")
    return row
