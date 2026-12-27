"""
rules.py - every measurement rule of the Website Navigation Analyzer.

Each measure from the thesis codebook (M1 to M7) is defined here, in one place,
so it can be explained and changed. measure.py only calls these functions.

All page-side rules run as JavaScript inside the loaded page (Playwright
page.evaluate). The Python wrappers below hold the thresholds and keywords.
"""

# ---------------------------------------------------------------------------
# General settings
# ---------------------------------------------------------------------------
VIEWPORT = {"width": 1920, "height": 1080}   # the "first screen"
SCREEN_HEIGHT = VIEWPORT["height"]            # used for M6 page length
PAGE_TIMEOUT_MS = 45000                       # give up loading a page after 45 s
SETTLE_MS = 2500                              # wait after load for late content
ARTICLES_TO_CHECK = 3                         # M4 / M7 look at 3 article pages

# ---------------------------------------------------------------------------
# Cookie banners: buttons we click to accept or close (English + German)
# ---------------------------------------------------------------------------
COOKIE_BUTTON_TEXTS = [
    "accept all", "accept", "agree", "i agree", "allow all", "ok", "got it",
    "alle akzeptieren", "akzeptieren", "zustimmen", "einverstanden",
    "alle zulassen", "annehmen", "ich stimme zu", "verstanden",
]

# JavaScript that removes common consent-manager overlays if clicking failed.
COOKIE_REMOVE_JS = """
() => {
  const sel = ['#usercentrics-root','#onetrust-consent-sdk','.fc-consent-root',
    '#didomi-host','#cmpbox','#cmpbox2','[id^="sp_message_container"]',
    '.cmp-root','#CybotCookiebotDialog','.qc-cmp2-container'];
  sel.forEach(s => document.querySelectorAll(s).forEach(e => e.remove()));
  document.documentElement.style.overflow = 'auto';
  document.body.style.overflow = 'auto';
}
"""

# ---------------------------------------------------------------------------
# M2 / M2b  Main menu
# Rule: the main menu is the <nav> (or role=navigation / header list) with the
# most visible links in the top 400 px of the page. Top-level items = visible
# direct links of that menu (not sub-menu links). The menu counts as HIDDEN
# when a visible "hamburger" / "menu" / "more" button exists and the visible
# top-level menu has fewer than 4 items.
# ---------------------------------------------------------------------------
MENU_TOP_ZONE_PX = 400
HIDDEN_MENU_MIN_VISIBLE = 4
MENU_BUTTON_WORDS = ["menu", "menü", "more", "mehr", "navigation", "hamburger",
                     "rubriken", "sections", "alle ressorts"]

MENU_JS = r"""
(args) => {
  const [topZone, buttonWords] = args;
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const cands = [...document.querySelectorAll('nav, [role=navigation], header ul')];
  let best = null, bestN = 0;
  for (const c of cands) {
    const r = c.getBoundingClientRect();
    if (r.top + window.scrollY > topZone) continue;
    // top-level links: links not nested inside a deeper list of the same menu
    const links = [...c.querySelectorAll('a')].filter(a => {
      if (!vis(a)) return false;
      const sub = a.closest('ul ul, ol ol, [class*=sub], [class*=dropdown]');
      return !(sub && c.contains(sub) && sub !== c);
    }).filter(a => a.innerText.trim().length > 1);
    if (links.length > bestN) { bestN = links.length; best = c; }
  }
  const items = best ? [...new Set([...best.querySelectorAll('a')].filter(vis)
      .filter(a => !(a.closest('ul ul, ol ol, [class*=sub], [class*=dropdown]') && best.contains(a.closest('ul ul, ol ol, [class*=sub], [class*=dropdown]'))))
      .map(a => ({text: a.innerText.trim().replace(/\s+/g,' '), href: a.href}))
      .filter(x => x.text.length > 1).map(x => JSON.stringify(x)))].map(s => JSON.parse(s)) : [];
  const btns = [...document.querySelectorAll('button, [role=button], a, [aria-label]')].filter(vis).filter(b => {
    const t = ((b.innerText||'') + ' ' + (b.getAttribute('aria-label')||'') + ' ' + (b.className||'')).toLowerCase();
    const r = b.getBoundingClientRect();
    return r.top < topZone && buttonWords.some(w => t.includes(w)) && t.length < 120;
  });
  return {items, hasMenuButton: btns.length > 0};
}
"""

def menu_is_hidden(n_visible_items: int, has_menu_button: bool) -> bool:
    """M2b: hidden when a menu button exists and fewer than 4 items are visible."""
    return has_menu_button and n_visible_items < HIDDEN_MENU_MIN_VISIBLE

# ---------------------------------------------------------------------------
# M3 / M3b  Search
# Rule: a search field is VISIBLE when an <input type=search> or an input whose
# name/placeholder/aria-label contains "search"/"such" is visible on the first
# screen. Position = where the search control (field or search button/icon) is
# on the first screen: "top-left", "top-center", "top-right", "elsewhere"
# or "none".
# ---------------------------------------------------------------------------
SEARCH_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const isSearch = el => {
    const t = ((el.getAttribute('type')||'') + ' ' + (el.getAttribute('name')||'') + ' ' +
      (el.getAttribute('placeholder')||'') + ' ' + (el.getAttribute('aria-label')||'') + ' ' +
      (el.getAttribute('title')||'') + ' ' + (el.className||'') + ' ' + (el.id||'') + ' ' + (el.innerText||'')).toLowerCase();
    return /search|such/.test(t);
  };
  const fields = [...document.querySelectorAll('input')].filter(i => vis(i) && isSearch(i) && i.getBoundingClientRect().top < innerHeight);
  const ctrls = [...document.querySelectorAll('input, button, a, [role=button], [role=search], svg')].filter(e => vis(e) && isSearch(e) && e.getBoundingClientRect().top < innerHeight);
  const el = fields[0] || ctrls[0];
  let position = 'none';
  if (el) {
    const r = el.getBoundingClientRect(); const cx = r.left + r.width/2;
    if (r.top > 300) position = 'elsewhere';
    else position = cx < innerWidth/3 ? 'top-left' : (cx < 2*innerWidth/3 ? 'top-center' : 'top-right');
  }
  return {fieldVisible: fields.length > 0, position};
}
"""

# ---------------------------------------------------------------------------
# M5 / M5b  Headlines above the fold, total links
# Rule: a headline is a visible h1-h4, or a link with at least 25 characters of
# text (teaser titles), whose top edge is inside the first 1080 px. Duplicates
# (same text) count once. M5b = number of distinct visible link targets (href)
# on the whole homepage.
# ---------------------------------------------------------------------------
HEADLINE_MIN_CHARS = 25

HEADLINES_JS = r"""
(minChars) => {
  window.scrollTo(0, 0);
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const seen = new Set();
  for (const el of document.querySelectorAll('h1, h2, h3, h4, a')) {
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.top < 0 || r.top >= innerHeight) continue;
    const t = (el.innerText || '').trim().replace(/\s+/g, ' ');
    if (el.tagName === 'A' && t.length < minChars) continue;
    if (el.tagName !== 'A' && (t.length < 15 || !el.querySelector('a') && !el.closest('a'))) continue;
    seen.add(t.toLowerCase());
  }
  const hrefs = new Set([...document.querySelectorAll('a[href]')].map(a => a.href.split('#')[0]).filter(h => h.startsWith('http')));
  return {headlines: seen.size, links: hrefs.size};
}
"""

# ---------------------------------------------------------------------------
# M6  Page length in screens
# Rule: full document height divided by the screen height (1080), 1 decimal.
# The page is scrolled to the bottom first so lazy-loaded content appears.
# ---------------------------------------------------------------------------
def page_length_screens(height_px: float) -> float:
    return round(height_px / SCREEN_HEIGHT, 1)

# ---------------------------------------------------------------------------
# Article detection (used by M1, M4, M7)
# Rule: an article link is a same-site link whose text has at least 25
# characters and whose URL path is long (>= 25 characters) or has a number
# or date in it - typical for news article URLs.
# ---------------------------------------------------------------------------
ARTICLE_LINKS_JS = r"""
(minChars) => {
  const host = location.hostname.replace(/^www\./, '');
  const out = [];
  for (const a of document.querySelectorAll('a[href]')) {
    let u; try { u = new URL(a.href); } catch (e) { continue; }
    if (!u.hostname.replace(/^www\./, '').endsWith(host)) continue;
    const t = (a.innerText || '').trim();
    if (t.length < minChars) continue;
    if (u.pathname.length >= 25 || /\d/.test(u.pathname)) out.push(u.href.split('#')[0]);
  }
  return [...new Set(out)];
}
"""

# ---------------------------------------------------------------------------
# M1  Menu depth
# Rule: number of clicks from the homepage to an article using the main menu.
#   1 click  = a main-menu item opens a section page, and...
#   Depth = 2 if that section page links directly to an article,
#   Depth = 3 if an article is only reached via a sub-section page.
# The tool tries up to 3 menu items and reports the smallest depth found.
# If no menu exists, depth is left empty.
# ---------------------------------------------------------------------------
MENU_DEPTH_MAX_ITEMS = 3
MENU_DEPTH_MAX = 3

# ---------------------------------------------------------------------------
# M4  Breadcrumbs
# Rule: an article page has breadcrumbs when it contains an element with
# "breadcrumb" in its class / id / aria-label, or schema.org BreadcrumbList.
# M4 is "yes" when breadcrumbs appear on at least 2 of the 3 checked articles
# (the same rule as in the thesis: consistent on articles).
# ---------------------------------------------------------------------------
BREADCRUMB_JS = r"""
() => !!document.querySelector('[class*=breadcrumb i], [id*=breadcrumb i], [aria-label*=breadcrumb i], nav[aria-label*=Brotkrumen i], [itemtype*=BreadcrumbList]')
   || /BreadcrumbList/.test([...document.querySelectorAll('script[type="application/ld+json"]')].map(s => s.textContent).join(' '))
"""
BREADCRUMB_MIN_ARTICLES = 2

# ---------------------------------------------------------------------------
# M7  Trust cues (0 to 4 points)
#   +1 About / Imprint link on the homepage   (about, impressum, imprint, über uns, who we are)
#   +1 Contact link on the homepage           (contact, kontakt)
#   +1 Author byline on articles              (on at least 2 of 3 articles)
#   +1 Date on articles                       (on at least 2 of 3 articles)
# ---------------------------------------------------------------------------
ABOUT_WORDS = ["about", "impressum", "imprint", "über uns", "ueber-uns", "who we are", "about us"]
CONTACT_WORDS = ["contact", "kontakt"]

TRUST_HOME_JS = r"""
(args) => {
  const [aboutW, contactW] = args;
  const links = [...document.querySelectorAll('a[href]')].map(a => ((a.innerText||'') + ' ' + a.href).toLowerCase());
  return {about: links.some(t => aboutW.some(w => t.includes(w))),
          contact: links.some(t => contactW.some(w => t.includes(w)))};
}
"""

ARTICLE_TRUST_JS = r"""
() => {
  const byline = !!document.querySelector('[rel=author], [class*=author i], [class*=byline i], [itemprop=author], [class*=autor i], meta[name=author]')
    || /"author"\s*:/.test([...document.querySelectorAll('script[type="application/ld+json"]')].map(s => s.textContent).join(' '));
  const date = !!document.querySelector('time, [itemprop=datePublished], meta[property="article:published_time"], [class*=date i], [class*=datum i]');
  return {byline, date};
}
"""
TRUST_ARTICLE_MIN = 2
