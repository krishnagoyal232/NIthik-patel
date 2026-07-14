# Company Valuation Screener & Return Forecaster

A Streamlit app that takes a company name and runs it through an 8-step
screen: P/E-vs-sector-median classification, PEG or trend-based selection,
a 6-ratio sector ranking, and multi-year return forecasts vs. its own
history, its sector, and the Nifty 50.

The selection rules (PEG threshold, the 9-point trend-analysis logic, and
the 6-ratio ranking method) are taken directly from your uploaded workbook
`Fundamental_analysis_of_Nifty_Realty_sector.xlsm`, not invented — see
"Methodology" below for exactly which cell/rule maps to which line of code,
and `test_logic.py` for a check against the workbook's own worked numbers.

## Setup

```bash
pip install -r requirements.txt
streamlit run app.py
```

Needs a normal internet connection to screener.in, moneycontrol.com, and
Yahoo Finance (via `yfinance`) — it was built and syntax/logic-tested in a
sandboxed environment that couldn't reach those sites, so **run it and
sanity-check the first company or two against the actual screener.in /
moneycontrol pages** before trusting it fully. If a page layout has
shifted, the affected field comes back empty and the app gives you a
manual-entry box instead of crashing — it doesn't silently guess.

## What each step does

| # | Step | Source |
|---|------|--------|
| 1-2 | Fetch P/E, compare to sector peer median, classify Overvalued/Growth vs Undervalued/Value | screener.in "Peer comparison" table |
| 3 | Overvalued → PEG filter (< 1.5, reject if negative) | `valuation.evaluate_peg` |
| 4 | Undervalued → 9-rule top-line/bottom-line trend analysis | `valuation.analyze_trend` |
| 5 | Ratio analysis + dense-rank across accepted peers | `ratios.rank_stocks`, moneycontrol.com ratios page |
| 6 | Forecast vs. own historical CAGR | `forecasting.build_return_comparison` |
| 7 | Forecast vs. sector & Nifty 50 CAGR | same |
| 8 | Forecast vs. sector's top historical performer & Nifty 50 | same |

## Methodology notes / where I made a judgment call

- **Median, not mean, for sector P/E** — your workbook explains this choice
  (robust to outliers, avoids large-cap names dominating a market-cap
  weighted average). Kept as-is.
- **Negative P/E companies are excluded** from the median and from being
  classified at all — matches the workbook excluding ABREL.
- **P/E exactly equal to the median classifies as Overvalued** — inferred
  from your workbook's own example (ANANTRAJ, P/E == median == 32.7,
  appears in the Overvalued table).
- **PEG threshold conflict**: your workbook's written rule says `< 1.5`;
  your chat message said `1.25`. Both are exposed as a sidebar setting,
  defaulting to 1.5 since that's the rule in the worked example.
- **Trend analysis "stable band"**: implemented as ±15% YoY change. Rule 5's
  "ignore exceptional single-year swings >25%, unless recurring" is
  implemented as: a >25% swing is ignored unless the very next year also
  swings >25% in the same direction, in which case it's treated as real.
- **Ratio ranking**: dense ranking (ties share a rank, no gaps) reproduces
  5 of the workbook's 6 "Sum of Ranks" values exactly; one (LODHA) is off
  by 1, which looks like a small manual slip in the original sheet — the
  Final Rank order it produces still matches exactly. See `test_logic.py`.
- **Forecasting (steps 6-8)** is a log-linear regression on historical
  monthly price (Yahoo Finance, `yfinance`), which is mathematically the
  same as extrapolating the historical CAGR forward, plus a residual-based
  band for the chart. This is a trend extrapolation, not a valuation model
  — it assumes the past trend continues. Treat directionally, not as
  investment advice.
- **Sector return benchmark** (step 7) uses a mapped NSE sectoral index
  ticker (e.g. `^CNXREALTY`) where available in `config.SECTOR_INDEX_TICKERS`,
  falling back to the average CAGR of the peer list if the sector isn't
  mapped. Extend that dict for sectors beyond the ones pre-filled.

## Files

- `app.py` — Streamlit UI, wires everything together
- `scraper.py` — screener.in + moneycontrol.com scraping (fragile by nature — see docstring)
- `valuation.py` — steps 1-4 (P/E classification, PEG, trend rules)
- `ratios.py` — step 5 (ratio ranking)
- `forecasting.py` — steps 6-8 (price history, forecast, comparisons)
- `config.py` — every threshold in one place, each with a comment on where it came from
- `test_logic.py` — validates the pure logic against your workbook's actual numbers (no network needed): `python3 test_logic.py`

## Known limitations

- Scraping breaks if either site changes its markup — this is inherent to
  not having a free official API for either source, not a bug you should
  expect zero maintenance on.
- Be a polite scraper: the full-sector screen loops over every peer with a
  0.5s delay between requests. Don't remove the delay or run it in a tight
  loop across many companies unattended — you risk getting rate-limited or
  blocked.
- `resolve_moneycontrol_code` depends on moneycontrol's autosuggest
  endpoint's exact response shape, which is the least-documented piece
  here — if ratio fetching silently returns nothing, check that function
  first with a one-off `print()` of the raw response.
- The forecast is only as good as "the last N years of price continues in
  a straight line on a log scale," which is a strong assumption. It's a
  first-pass screen, not a reason to buy or sell anything.
