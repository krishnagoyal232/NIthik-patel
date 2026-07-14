"""
Live data scraping for screener.in and moneycontrol.com.

IMPORTANT — read this before relying on it:
Both sites are HTML-scraped, not accessed via an official API (neither
offers a free public API). That means:
  1. This WILL break if either site changes its page markup. It was written
     against each site's structure as of well-known, long-standing layout
     conventions, but it has NOT been tested against a live response in this
     environment (the build sandbox has no internet access to these
     domains) -- so double-check the first few runs against the site itself.
  2. Every function returns None / empty on failure instead of raising, and
     app.py offers manual-entry fallbacks so one broken selector doesn't
     kill the whole app.
  3. Be a polite scraper: this module makes a handful of requests per
     company lookup, not thousands. Don't loop it over an entire index
     unattended -- you can get rate-limited or IP-blocked.
"""

import re
import time
import requests
import pandas as pd
from bs4 import BeautifulSoup

from config import HEADERS, REQUEST_TIMEOUT

SCREENER_BASE = "https://www.screener.in"
MONEYCONTROL_SEARCH = "https://www.moneycontrol.com/mccode/common/autosuggestion_solr.php"


def _get(url, params=None):
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=REQUEST_TIMEOUT)
        if r.status_code != 200:
            return None
        return r
    except requests.RequestException:
        return None


def _to_float(text):
    """Parse a screener/moneycontrol number cell into a float. Handles
    commas, %, ₹, parentheses-as-negative, and 'Nan' / '--' placeholders."""
    if text is None:
        return None
    s = str(text).strip().replace(",", "").replace("%", "").replace("₹", "")
    if s in ("", "-", "--", "NA", "N/A", "Nan"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        val = float(s)
        return -val if neg else val
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Company name -> screener.in symbol resolution
# ---------------------------------------------------------------------------
def resolve_screener_symbol(company_name):
    """Uses screener.in's own search-suggestion endpoint (the same one that
    powers the search box on screener.in) to resolve a free-text company
    name to its screener URL slug (== NSE symbol in most cases)."""
    r = _get(f"{SCREENER_BASE}/api/company/search/", params={"q": company_name})
    if r is None:
        return None
    try:
        results = r.json()
    except ValueError:
        return None
    if not results:
        return None
    # results look like [{"id": ..., "name": "...", "url": "/company/DLF/consolidated/"}, ...]
    top = results[0]
    url = top.get("url", "")
    match = re.search(r"/company/([A-Z0-9\-&]+)/", url)
    return match.group(1) if match else None


def screener_company_url(symbol, consolidated=True):
    tail = "consolidated/" if consolidated else ""
    return f"{SCREENER_BASE}/company/{symbol}/{tail}"


# ---------------------------------------------------------------------------
# Overview: P/E, current price, industry P/E (top-ratios strip on the page)
# ---------------------------------------------------------------------------
def get_overview(symbol):
    """Pulls the top 'ratios' strip on a screener.in company page:
    Market Cap, Current Price, P/E, Industry P/E (if shown), ROE, etc."""
    r = _get(screener_company_url(symbol))
    if r is None:
        r = _get(screener_company_url(symbol, consolidated=False))
    if r is None:
        return None

    soup = BeautifulSoup(r.text, "lxml")
    out = {}

    # screener.in renders top ratios as <li class="flex ..."> blocks with a
    # <span class="name">Label</span> and <span class="number">Value</span>.
    for li in soup.select("#top-ratios li"):
        name_el = li.select_one(".name")
        val_el = li.select_one(".number")
        if not name_el or not val_el:
            continue
        label = name_el.get_text(strip=True)
        value = _to_float(val_el.get_text(strip=True))
        out[label] = value

    name_el = soup.select_one("h1.margin-0")
    out["company_name"] = name_el.get_text(strip=True) if name_el else symbol

    return out if out else None


# ---------------------------------------------------------------------------
# Peer comparison table -> gives us the sector/peer P/E set directly
# ---------------------------------------------------------------------------
def get_peer_comparison(symbol):
    """screener.in's 'Peer comparison' table already groups a company with
    its industry peers and lists each one's P/E -- this IS the sector P/E
    set the workbook computes a median over, so we use it directly instead
    of maintaining our own sector->company mapping."""
    r = _get(screener_company_url(symbol))
    if r is None:
        return None

    soup = BeautifulSoup(r.text, "lxml")
    table = soup.select_one("#peers table")
    if table is None:
        return None

    headers = [th.get_text(strip=True) for th in table.select("thead th")]
    rows = []
    for tr in table.select("tbody tr"):
        cells = tr.select("td")
        if not cells:
            continue
        row = {}
        for h, c in zip(headers, cells):
            link = c.select_one("a")
            row[h] = link.get_text(strip=True) if link else c.get_text(strip=True)
        rows.append(row)

    if not rows:
        return None

    df = pd.DataFrame(rows)
    # normalize the column that holds P/E -- screener labels it "P/E"
    pe_col = next((c for c in df.columns if c.strip().upper() == "P/E"), None)
    name_col = next((c for c in df.columns if "name" in c.lower()), df.columns[0])
    if pe_col is None:
        return None

    df = df.rename(columns={name_col: "Name", pe_col: "P/E"})
    df["P/E"] = df["P/E"].apply(_to_float)
    return df[["Name", "P/E"]].dropna(subset=["Name"])


# ---------------------------------------------------------------------------
# Annual Profit & Loss (top line / bottom line trend + EPS growth for PEG)
# ---------------------------------------------------------------------------
def get_profit_loss(symbol):
    """Returns a DataFrame indexed by fiscal year with columns:
    Sales, Net Profit, EPS  (as many years as screener shows, usually
    10-12). This feeds both the PEG's EPS-growth input and the
    top-line/bottom-line trend analysis."""
    r = _get(screener_company_url(symbol))
    if r is None:
        return None

    soup = BeautifulSoup(r.text, "lxml")
    section = soup.select_one("#profit-loss")
    if section is None:
        return None
    table = section.select_one("table")
    if table is None:
        return None

    header_cells = table.select("thead tr th")
    years = [th.get_text(strip=True) for th in header_cells[1:]]

    data = {}
    for tr in table.select("tbody tr"):
        cells = tr.select("td")
        if not cells:
            continue
        row_label = cells[0].get_text(strip=True)
        values = [_to_float(c.get_text(strip=True)) for c in cells[1:]]
        data[row_label] = values

    def find_row(*keywords):
        for label, values in data.items():
            low = label.lower()
            if all(k in low for k in keywords):
                return values
        return None

    sales = find_row("sales") or find_row("revenue")
    net_profit = find_row("net profit")
    eps = find_row("eps")

    if sales is None or net_profit is None:
        return None

    n = min(len(years), len(sales), len(net_profit))
    df = pd.DataFrame({
        "Year": years[:n],
        "Sales": sales[:n],
        "Net Profit": net_profit[:n],
        "EPS": (eps[:n] if eps else [None] * n),
    })
    return df


# ---------------------------------------------------------------------------
# moneycontrol.com — used for the 6-ratio panel (Current/Quick ratio aren't
# reliably on screener.in's standard ratio set; moneycontrol's Ratios page
# has all six on one page).
# ---------------------------------------------------------------------------
def resolve_moneycontrol_code(company_name):
    """Uses moneycontrol's autosuggest endpoint (powers its own search box)
    to resolve a company name to its internal sc_id / URL slug."""
    r = _get(MONEYCONTROL_SEARCH, params={
        "classic": "true", "query": company_name, "type": "1", "format": "json",
    })
    if r is None:
        return None
    try:
        results = r.json()
    except ValueError:
        return None
    if not results:
        return None
    top = results[0]
    # response shape varies; try the common keys
    return {
        "sc_id": top.get("sc_id") or top.get("id"),
        "link_src": top.get("link_src"),
        "name": top.get("name") or top.get("stock_name"),
    }


def get_moneycontrol_ratios(company_name):
    """Fetches Current Ratio, Quick Ratio, Debt/Equity, Interest Coverage,
    ROE (RONW), and Net Profit Margin from moneycontrol's ratios page."""
    resolved = resolve_moneycontrol_code(company_name)
    if not resolved or not resolved.get("link_src"):
        return None

    ratios_url = resolved["link_src"].replace("/company-facts/", "/financials/") \
        if "/company-facts/" in (resolved["link_src"] or "") else resolved["link_src"]
    # moneycontrol ratio pages generally live at .../ratiosVI/<code> off the
    # base company slug; if link_src already points at a ratios-capable page
    # this fetch will still work since we search the whole DOM for labels.
    r = _get(ratios_url)
    if r is None:
        return None

    soup = BeautifulSoup(r.text, "lxml")
    text_rows = soup.select("table tr")

    wanted = {
        "Current Ratio": "Current Ratio",
        "Quick Ratio": "Quick Ratio",
        "Debt/Equity Ratio": "Debt Equity Ratio",
        "Interest Coverage Ratio": "Interest Cover",
        "Return on Equity Ratio": "Return on Net Worth",
        "Net Profit Margin Ratio": "Net Profit Margin",
    }

    found = {}
    for tr in text_rows:
        cells = tr.find_all("td")
        if len(cells) < 2:
            continue
        label = cells[0].get_text(strip=True)
        for out_key, match_text in wanted.items():
            if match_text.lower() in label.lower() and out_key not in found:
                # take the most recent (first) numeric column
                for c in cells[1:]:
                    val = _to_float(c.get_text(strip=True))
                    if val is not None:
                        found[out_key] = val
                        break

    return found if found else None


def polite_delay(seconds=1.0):
    """Call between scrape calls in a loop (e.g. across a peer list) to
    avoid hammering the source site."""
    time.sleep(seconds)
