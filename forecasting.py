"""
Steps 6-8: forecasting and return comparisons.

Method (stated plainly so nobody mistakes this for a rigorous valuation
model): this is a CAGR / log-linear-regression extrapolation of historical
price, NOT a DCF or analyst-estimate-based forecast. It's a reasonable way
to answer "does this look set to keep beating X" using only free price
history, but it assumes the historical trend continues, which real markets
routinely violate. Treat the output as directional, not predictive.
"""

import numpy as np
import pandas as pd
import yfinance as yf

from config import NSE_SUFFIX, NIFTY50_TICKER, SECTOR_INDEX_TICKERS


def _ticker(symbol):
    return symbol if symbol.startswith("^") else f"{symbol}{NSE_SUFFIX}"


def get_price_history(symbol, years=10):
    """Daily close prices for `years` back, resampled to monthly for a
    cleaner regression / chart."""
    tkr = yf.Ticker(_ticker(symbol))
    hist = tkr.history(period=f"{years}y", interval="1mo", auto_adjust=True)
    if hist is None or hist.empty:
        return None
    return hist["Close"].dropna()


def compute_cagr(price_series):
    """Annualized return over the full span of the series."""
    if price_series is None or len(price_series) < 2:
        return None
    start, end = price_series.iloc[0], price_series.iloc[-1]
    n_years = (price_series.index[-1] - price_series.index[0]).days / 365.25
    if start <= 0 or n_years <= 0:
        return None
    return (end / start) ** (1 / n_years) - 1


def forecast_prices(price_series, horizon_years):
    """Log-linear regression on historical price -> projects forward.
    This is mathematically equivalent to extrapolating at the series'
    historical CAGR, but also gives us residual-based error bands.
    Returns (forecast_series, lower_band, upper_band)."""
    if price_series is None or len(price_series) < 6:
        return None, None, None

    y = np.log(price_series.values)
    x = np.arange(len(y))
    slope, intercept = np.polyfit(x, y, 1)
    residuals = y - (slope * x + intercept)
    resid_std = residuals.std()

    future_months = horizon_years * 12
    future_x = np.arange(len(y), len(y) + future_months)
    future_log = slope * future_x + intercept

    future_dates = pd.date_range(
        price_series.index[-1], periods=future_months + 1, freq="MS"
    )[1:]

    forecast = pd.Series(np.exp(future_log), index=future_dates)
    lower = pd.Series(np.exp(future_log - 1.96 * resid_std), index=future_dates)
    upper = pd.Series(np.exp(future_log + 1.96 * resid_std), index=future_dates)
    return forecast, lower, upper


def forecast_cagr(price_series, horizon_years):
    """Implied annualized forward return from the same regression used in
    forecast_prices, without needing the full projected series."""
    forecast, _, _ = forecast_prices(price_series, horizon_years)
    if forecast is None:
        return None
    return compute_cagr(pd.concat([price_series.iloc[[-1]], forecast.iloc[[-1]]]))


def sector_average_cagr(peer_symbols, years=10):
    """Average historical CAGR across a peer list -- used as the 'industry
    return' benchmark when no clean sector index ticker is mapped."""
    cagrs = []
    for sym in peer_symbols:
        hist = get_price_history(sym, years=years)
        c = compute_cagr(hist)
        if c is not None:
            cagrs.append(c)
    return float(np.mean(cagrs)) if cagrs else None


def get_sector_index_cagr(sector_key, years=10):
    ticker = SECTOR_INDEX_TICKERS.get(sector_key.lower())
    if not ticker:
        return None
    hist = get_price_history(ticker, years=years)
    return compute_cagr(hist)


def get_nifty_cagr(years=10):
    hist = get_price_history(NIFTY50_TICKER, years=years)
    return compute_cagr(hist)


def build_return_comparison(symbol, peer_symbols, sector_key, years=10, forecast_horizon=5):
    """Assembles everything steps 6-8 need in one call:
      - own historical CAGR + forecast CAGR (step 6: beats its own return?)
      - sector CAGR (index if mapped, else peer average) (step 7)
      - Nifty 50 CAGR (step 7)
      - each peer's own CAGR, for 'sector leaders' comparison (step 8)
    """
    own_hist = get_price_history(symbol, years=years)
    own_cagr = compute_cagr(own_hist)
    own_forecast_cagr = forecast_cagr(own_hist, forecast_horizon) if own_hist is not None else None

    sector_cagr = get_sector_index_cagr(sector_key, years=years)
    if sector_cagr is None:
        sector_cagr = sector_average_cagr(peer_symbols, years=years)

    nifty_cagr = get_nifty_cagr(years=years)

    peer_cagrs = {}
    for sym in peer_symbols:
        hist = get_price_history(sym, years=years)
        c = compute_cagr(hist)
        if c is not None:
            peer_cagrs[sym] = c
    top_performer = max(peer_cagrs.items(), key=lambda kv: kv[1]) if peer_cagrs else (None, None)

    return {
        "own_price_history": own_hist,
        "own_historical_cagr": own_cagr,
        "own_forecast_cagr": own_forecast_cagr,
        "sector_cagr": sector_cagr,
        "nifty_cagr": nifty_cagr,
        "peer_cagrs": peer_cagrs,
        "top_performer": top_performer,
        "beats_own_history": (
            own_forecast_cagr is not None and own_cagr is not None
            and own_forecast_cagr > own_cagr
        ),
        "beats_sector": (
            own_forecast_cagr is not None and sector_cagr is not None
            and own_forecast_cagr > sector_cagr
        ),
        "beats_nifty": (
            own_forecast_cagr is not None and nifty_cagr is not None
            and own_forecast_cagr > nifty_cagr
        ),
        "beats_top_performer": (
            own_forecast_cagr is not None and top_performer[1] is not None
            and own_forecast_cagr > top_performer[1]
        ),
    }
