# Wayfinder Atlas
*Cross-Cultural Website Navigation Analyzer*

A small tool that runs on your own laptop. It opens news homepages in an invisible browser, measures their navigation design (codebook M1 to M7 from the thesis *Cultural Differences in Web Navigation*, A. Murtaza, TU Chemnitz) and compares countries.

## 1. Install (once)

1. Install **Python 3.11 or newer** from https://www.python.org/downloads/.
   During setup, tick **"Add python.exe to PATH"**.
2. Unzip this folder somewhere, for example on your Desktop.

That is all. Everything else is installed automatically on the first start.

(Manual install, if you prefer the terminal:
`pip install -r requirements.txt` and then `python -m playwright install chromium`.)

## 2. Start

Double-click **`START_ANALYZER.bat`**.

- The first start takes a few minutes. It creates a private Python environment, installs the packages and downloads the Chromium browser.
- Then your browser opens **http://localhost:8000** automatically.
- Keep the black window open while you work. Closing it stops the tool.

## 3. Use

1. **Enter the websites.** Use one per line in the form `code, country, url`, for example:
   ```
   PK-NAT-01, Pakistan, https://www.dawn.com
   DE-PUB-01, Germany, https://www.tagesschau.de
   ```
   Or upload a CSV file with the columns `code, country, url`. See `sample_sites.csv` for an example.
2. Click **Start analysis**. A progress bar shows which site is being measured. Each site takes about 30 to 90 seconds.
3. **Results per site:** a sortable table with every measure and a thumbnail of the first screen.
   - Click a thumbnail to see the full page.
   - Click **log** to see every step the tool took.
   - Sites that could not be opened (timeout, blocked) are marked red with the error. The tool continues with the next site.
4. **Country comparison:**
   - mean and median per country
   - a Mann-Whitney U test for each measure, with a plain-language meaning
   - a bar chart and a dot plot, where each dot is one site
5. **Export:** download the results as CSV or Excel. The Excel file has the results plus the country comparison. You can also download all screenshots and logs as a ZIP.

All results are saved in the `results` folder, one sub-folder per run. Each site has:
- `first_screen.png`
- `full_page.png`
- `page.html`
- `log.txt`
- `result.json`

Earlier runs can be opened again from the start page ("Open earlier run").

## 4. The measures and their exact rules

All rules are in **`rules.py`**, with comments, so they can be explained and changed in one place. The screen size is 1920 × 1080 px (the "first screen").

| Code | Measure | Exact counting rule |
|---|---|---|
| M1 | Menu depth (clicks) | The tool clicks up to 3 main-menu items. If the section page that opens links straight to an article, depth = 2. If an article can only be reached through a sub-section page, depth = 3. The smallest depth found is reported. An article link is a same-site link with at least 25 characters of text and an article-like address (long path or contains a number/date). |
| M2 | Top-level menu items | The main menu is the `<nav>` (or navigation list in the header) with the most visible links in the top 400 px. Its visible top-level links are counted; sub-menu and dropdown links are not. If the menu is hidden, the tool opens it first and then counts. |
| M2b | Hidden menu | Yes, when a menu / hamburger / "More" button exists and fewer than 4 menu items are visible without clicking. |
| M3 | Search position | Where the search field or search button is on the first screen: top-left, top-center, top-right, elsewhere, or none. |
| M3b | Visible search field | Yes, when a search input field is visible on the first screen without clicking. |
| M4 | Breadcrumbs | 3 article pages are opened. Breadcrumbs count when an element with "breadcrumb" in its class, id or label exists, or schema.org BreadcrumbList data. Yes = found on at least 2 of the 3 articles. |
| M5 | Headlines on the first screen | Visible headings (h1–h4 with a link) and teaser links with at least 25 characters, whose top edge is inside the first 1080 px. Each text is counted once. |
| M5b | Total links | Number of different link addresses on the whole homepage, after scrolling to the bottom. |
| M6 | Page length (screens) | Full page height after scrolling to the bottom (so lazy content loads), divided by 1080, rounded to 1 decimal. |
| M7 | Trust cues (0–4) | 1 point each for: an About/Imprint link on the homepage; a contact link on the homepage; an author byline on at least 2 of 3 articles; a date on at least 2 of 3 articles. The detail is shown when you hover over the value. |

**Cookie banners:** the tool first clicks a button such as Accept, Accept all, Agree, Alle akzeptieren, Akzeptieren, Zustimmen or Einverstanden. Then it removes remaining consent overlays (Usercentrics, OneTrust, Didomi and others) before measuring.

## 5. Statistics

- **Mann-Whitney U test** (two-sided), the same test as in the thesis. It compares the two countries without assuming normal data.
- **r** is the effect size (z ÷ √N): .1 small, .3 medium, .5 large.
- **Meaning:**
  - p < .05: "significant difference"
  - p < .10: "tendency, not significant"
  - otherwise: "no clear difference"
- A test needs at least 2 sites per country and exactly 2 countries.

## 6. Notes

- The tool measures the **live** websites as they are today. The numbers can differ from the thesis, which used archived pages from 28 September 2026.
- Automatic rules are an approximation of manual coding. Always check unusual values with the screenshot and the log. Some sites block automated browsers, and menus differ in structure.
- If Chromium could not be downloaded, the tool uses your installed Google Chrome or Microsoft Edge instead.

## Files

| File | Purpose |
|---|---|
| `START_ANALYZER.bat` | Double-click to install what is missing and start the tool |
| `app.py` | Web server: start page, background jobs, exports |
| `rules.py` | All measurement rules (M1–M7), commented |
| `measure.py` | Opens one site with Playwright and applies the rules |
| `stats.py` | Mean, median and Mann-Whitney U test per country |
| `static/index.html` | The user interface |
| `sample_sites.csv` | Example input file |

## AI comparison (optional): ChatGPT, Claude and Gemini

Wayfinder Atlas can ask three AI models to code the same homepage screenshots and compare their answers with the measured values.

1. Get API keys (each provider charges per request; a run of 20 sites usually costs only a few cents to a few euros):
   - ChatGPT: https://platform.openai.com/api-keys
   - Claude: https://console.anthropic.com/settings/keys
   - Gemini: https://aistudio.google.com/apikey
2. In the tool, click **API keys**, paste the keys and click **Save keys**. They are stored only in `api_keys.env` in this folder. Never share that file.
3. Tick the models you want and click **Start analysis**.

What the AIs answer (from the first-screen and full-page screenshots): M2 menu items, M2b hidden menu, M3 search position, M3b visible search field, M5 headlines on the first screen, M6 page length in screens, M7 imprint/contact links. M1 menu depth and M4 breadcrumbs need clicks on other pages, so they stay rule-based only.

Results (card 5 and the Excel sheets "AI vs measurement" and "Country result per source"):
- **Agreement %** per model and measure. Numbers count as the same within a tolerance (M2 ±1, M5 ±2, M6 ±0.5 screens); categories must match exactly (with Cohen's kappa).
- **All AIs agree %**: how often the three models gave the same answer.
- **Country difference per source**: the Mann-Whitney U test run on the measured values and on each AI's answers.
- **Answers per website**: values that differ from the measurement are highlighted.

Optional: set `OPENAI_MODEL`, `ANTHROPIC_MODEL` or `GEMINI_MODEL` in `api_keys.env` to use another model version.

## Online version

The online version runs the same code in Docker on Render's free plan (see `Dockerfile` and `render.yaml`). Differences: at most 5 websites per run, the free server sleeps after 15 minutes without visitors (the first visit then takes about a minute), and AI API keys are set by the owner as server secrets (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`), not in the page. Results are kept only until the server restarts, so download the Excel file after each run.
