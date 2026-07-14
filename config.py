"""
Central configuration and constants.

All thresholds here are taken directly from
'Fundamental_analysis_of_Nifty_Realty_sector.xlsm' (Analysis sheet notes),
with one exception clearly marked below.
"""

# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
# screener.in and moneycontrol.com both block requests that don't look like
# a real browser. A realistic User-Agent is required or you'll get 403s.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
REQUEST_TIMEOUT = 15  # seconds

# ---------------------------------------------------------------------------
# VALUATION THRESHOLDS  (source: Analysis sheet)
# ---------------------------------------------------------------------------
# The workbook's own written rule says PEG < 1.5 -> accept, else reject.
# The user's original chat message said 1.25. Since these conflict, both are
# exposed as an adjustable setting in the Streamlit sidebar, defaulting to
# the workbook's value (1.5) since that's the documented, worked-example rule.
DEFAULT_PEG_THRESHOLD = 1.5
ALT_PEG_THRESHOLD = 1.25  # what the user asked for in chat -- offered as a toggle

# "Fluctuation" bands for top-line/bottom-line trend analysis (rule 4 & 5)
STABLE_BAND_PCT = 15.0      # within +-15% YoY change = "stable/constant growth"
EXCEPTIONAL_SINGLE_YEAR_PCT = 25.0  # a single-year swing > this is ignored as an outlier,
                                     # UNLESS it repeats (recurring trend)
COVID_EXCEPTION_YEARS = {2020, 2021}  # rule 7: ignore anomalies from these FYs
MAX_NEGATIVE_PAT_YEARS = 3   # rule 6: more than this many negative-PAT years -> downtrend flag
RECENT_WINDOW_YEARS = 5      # rule 6 & 8: "last 5 years" window used in two different rules

# ---------------------------------------------------------------------------
# RATIO ANALYSIS  (source: Ratios sheet)
# ---------------------------------------------------------------------------
# direction=True  -> higher is better (gets rank 1)
# direction=False -> lower is better (gets rank 1)
RATIO_DIRECTIONS = {
    "Current Ratio": True,
    "Quick Ratio": True,
    "Debt/Equity Ratio": False,
    "Interest Coverage Ratio": True,
    "Return on Equity Ratio": True,
    "Net Profit Margin Ratio": True,
}

# ---------------------------------------------------------------------------
# MARKET / FORECASTING
# ---------------------------------------------------------------------------
NSE_SUFFIX = ".NS"
NIFTY50_TICKER = "^NSEI"

# Sector index tickers on Yahoo Finance, for step 7/8 "beats industry returns".
# Extend this as you cover more sectors. Falls back to a peer-average return
# if the sector isn't mapped.
SECTOR_INDEX_TICKERS = {
    "realty": "^CNXREALTY",
    "banking": "^NSEBANK",
    "it": "^CNXIT",
    "pharma": "^CNXPHARMA",
    "auto": "^CNXAUTO",
    "fmcg": "^CNXFMCG",
    "metal": "^CNXMETAL",
    "energy": "^CNXENERGY",
}

MIN_FORECAST_YEARS = 5
MAX_FORECAST_YEARS = 10
