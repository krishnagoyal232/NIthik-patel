"""
Step 1-4 logic: valuation classification, PEG filter, trend analysis.

Every rule here maps directly to a numbered rule in the 'Analysis' sheet of
Fundamental_analysis_of_Nifty_Realty_sector.xlsm. Rule 10 ("follow all the
above points diligently...") isn't a real rule -- it's acknowledged in the
sheet itself as filler to round the list to 10 -- so it's not implemented.
"""

import numpy as np
import pandas as pd

from config import (
    STABLE_BAND_PCT,
    EXCEPTIONAL_SINGLE_YEAR_PCT,
    COVID_EXCEPTION_YEARS,
    MAX_NEGATIVE_PAT_YEARS,
    RECENT_WINDOW_YEARS,
)


# ---------------------------------------------------------------------------
# Step 1-2: P/E vs sector median
# ---------------------------------------------------------------------------
def sector_median_pe(peer_pe_series):
    """Median P/E across peers, excluding negative/None P/E values.
    The workbook explicitly excludes negative-P/E companies (e.g. ABREL,
    'not considering due to negative P/E') and explains its choice of
    median over mean: it's robust to the extreme values a loss-making or
    richly-valued outlier would otherwise introduce, and unlike a market-cap
    weighted average, it doesn't let large-cap names dominate the sector
    benchmark."""
    clean = [pe for pe in peer_pe_series if pe is not None and pe > 0]
    if not clean:
        return None
    return float(np.median(clean))


def classify_valuation(pe, median_pe):
    """Returns 'Overvalued/Growth', 'Undervalued/Value', or None if the
    company itself has a negative P/E (excluded, same as the workbook)."""
    if pe is None or pe <= 0:
        return None
    if median_pe is None:
        return None
    # A P/E exactly equal to the median is classified as overvalued in the
    # workbook (ANANTRAJ, P/E == median == 32.7, appears in the Overvalued
    # table) -- so the undervalued side is strictly-less-than, not <=.
    return "Overvalued/Growth" if pe >= median_pe else "Undervalued/Value"


# ---------------------------------------------------------------------------
# Step 3: PEG filter for overvalued/growth stocks
# ---------------------------------------------------------------------------
def compute_peg(pe, eps_growth_pct):
    """PEG = P/E / EPS growth rate (%, e.g. 12.3 for 12.3%)."""
    if pe is None or eps_growth_pct is None or eps_growth_pct == 0:
        return None
    return pe / eps_growth_pct


def evaluate_peg(peg, threshold):
    """Rule 1: PEG >= threshold -> reject. Rule 2: PEG negative -> reject."""
    if peg is None:
        return "Reject", "PEG could not be computed (missing EPS growth data)."
    if peg < 0:
        return "Reject", f"PEG is negative ({peg:.2f})."
    if peg >= threshold:
        return "Reject", f"PEG {peg:.2f} >= threshold {threshold}."
    return "Accept", f"PEG {peg:.2f} < threshold {threshold}."


# ---------------------------------------------------------------------------
# Step 4: Top-line / bottom-line trend analysis for undervalued/value stocks
# ---------------------------------------------------------------------------
def _yoy_changes(values, years):
    """% change year-over-year, skipping None values and flagging the FY the
    change lands in (used for the COVID exception, rule 7)."""
    changes = []
    for i in range(1, len(values)):
        prev, curr = values[i - 1], values[i]
        if prev is None or curr is None or prev == 0:
            continue
        pct = (curr - prev) / abs(prev) * 100
        fy = _year_to_int(years[i])
        changes.append({"year": years[i], "fy": fy, "pct": pct})
    return changes


def _year_to_int(year_label):
    """screener.in year labels look like 'Mar-24' or 'Mar 2024'."""
    digits = "".join(ch for ch in str(year_label) if ch.isdigit())
    if not digits:
        return None
    val = int(digits[-2:]) if len(digits) <= 2 else int(digits[-4:])
    if val < 100:
        val += 2000 if val < 50 else 1900
    return val


def _direction_from_changes(changes):
    """Classifies a series of YoY % changes into Increasing / Decreasing /
    Fluctuating(stable), applying rules 4, 5 and 7 along the way.

    Rule 4: swings within +-STABLE_BAND_PCT count as stable growth.
    Rule 5: a single-year swing beyond EXCEPTIONAL_SINGLE_YEAR_PCT is
            ignored as an outlier UNLESS it recurs (i.e. shows up 2+ years
            running), in which case it's treated as a real trend, not noise.
    Rule 7: any swing landing in FY2020 or FY2021 is ignored (COVID years).
    """
    filtered = [c for c in changes if c["fy"] not in COVID_EXCEPTION_YEARS]

    # detect recurring extreme swings (2+ consecutive years beyond the
    # exceptional threshold, in the same direction) -- these are NOT ignored
    kept = []
    i = 0
    while i < len(filtered):
        c = filtered[i]
        if abs(c["pct"]) > EXCEPTIONAL_SINGLE_YEAR_PCT:
            same_dir_next = (
                i + 1 < len(filtered)
                and abs(filtered[i + 1]["pct"]) > EXCEPTIONAL_SINGLE_YEAR_PCT
                and np.sign(filtered[i + 1]["pct"]) == np.sign(c["pct"])
            )
            if same_dir_next:
                kept.append(c)  # recurring -> real trend, keep it
            # else: single-year exceptional swing -> ignored (rule 5)
        else:
            kept.append(c)
        i += 1

    if not kept:
        return "Fluctuating"

    pct_values = [c["pct"] for c in kept]
    n_up = sum(1 for p in pct_values if p > STABLE_BAND_PCT)
    n_down = sum(1 for p in pct_values if p < -STABLE_BAND_PCT)
    n_stable = len(pct_values) - n_up - n_down

    if n_up >= n_down and n_up >= n_stable and n_up > 0:
        return "Increasing"
    if n_down > n_up and n_down > n_stable:
        return "Decreasing"
    return "Fluctuating"  # rule 4: net-stable within the band -> treated as select-worthy


def analyze_trend(pl_df):
    """
    pl_df: DataFrame with columns Year, Sales, Net Profit (oldest -> newest).
    Returns dict: {top_line, bottom_line, negative_pat_flag, decision, reasons}
    """
    if pl_df is None or len(pl_df) < 2:
        return {"decision": "Reject", "reasons": ["Not enough P&L history to analyze."]}

    years = pl_df["Year"].tolist()
    sales = pl_df["Sales"].tolist()
    profit = pl_df["Net Profit"].tolist()

    # Rule 8: if 10y of data isn't conclusive, fall back to last 5y only.
    def evaluate_window(y, s, p):
        top = _direction_from_changes(_yoy_changes(s, y))
        bottom = _direction_from_changes(_yoy_changes(p, y))
        return top, bottom

    top_line, bottom_line = evaluate_window(years, sales, profit)
    reasons = [f"Top line (Sales): {top_line}", f"Bottom line (Net Profit): {bottom_line}"]

    if top_line == "Fluctuating" and bottom_line == "Fluctuating" and len(years) > RECENT_WINDOW_YEARS:
        y5, s5, p5 = years[-RECENT_WINDOW_YEARS:], sales[-RECENT_WINDOW_YEARS:], profit[-RECENT_WINDOW_YEARS:]
        top_line, bottom_line = evaluate_window(y5, s5, p5)
        reasons.append(f"10-year read was inconclusive; re-evaluated on last {RECENT_WINDOW_YEARS}y: "
                        f"Top line: {top_line}, Bottom line: {bottom_line}")

    # Rule 6: more than MAX_NEGATIVE_PAT_YEARS negative-PAT years, with over
    # half of those in the most recent RECENT_WINDOW_YEARS -> reject outright.
    negative_years = [(y, p) for y, p in zip(years, profit) if p is not None and p < 0]
    recent_years_set = set(years[-RECENT_WINDOW_YEARS:])
    negative_recent = [y for y, _ in negative_years if y in recent_years_set]
    neg_pat_reject = False
    if len(negative_years) > MAX_NEGATIVE_PAT_YEARS:
        if len(negative_years) == 0 or (len(negative_recent) / max(len(negative_years), 1)) > 0.5:
            neg_pat_reject = True
            reasons.append(
                f"{len(negative_years)} negative-PAT years found, >{MAX_NEGATIVE_PAT_YEARS} threshold, "
                f"with over half in the last {RECENT_WINDOW_YEARS}y -> downtrend flag (rule 6)."
            )

    # Decision matrix, rules 1-3 and 9
    if neg_pat_reject:
        decision = "Reject"
    elif top_line == "Decreasing" and bottom_line == "Decreasing":
        decision = "Reject"
        reasons.append("Both top and bottom line in downtrend (rule 9).")
    elif top_line in ("Increasing", "Fluctuating") or bottom_line in ("Increasing", "Fluctuating"):
        decision = "Accept"
    else:
        decision = "Reject"

    return {
        "top_line": top_line,
        "bottom_line": bottom_line,
        "decision": decision,
        "reasons": reasons,
    }
