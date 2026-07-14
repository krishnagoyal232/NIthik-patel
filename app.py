"""
Streamlit app: mention a company -> full valuation screen, sector ratio
ranking, and multi-year return forecasting.

Run with:  streamlit run app.py
"""

import time
import pandas as pd
import numpy as np
import streamlit as st
import plotly.graph_objects as go

import scraper
import valuation
import ratios as ratios_module
import forecasting
from config import (
    DEFAULT_PEG_THRESHOLD, ALT_PEG_THRESHOLD, SECTOR_INDEX_TICKERS,
    MIN_FORECAST_YEARS, MAX_FORECAST_YEARS,
)

st.set_page_config(page_title="Stock Screener & Forecaster", layout="wide")

# ---------------------------------------------------------------------------
# Sidebar — settings & disclaimer
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Settings")

    peg_choice = st.radio(
        "PEG threshold",
        [f"{DEFAULT_PEG_THRESHOLD} (from your workbook's stated rule)",
         f"{ALT_PEG_THRESHOLD} (what you mentioned in chat)",
         "Custom"],
    )
    if peg_choice.startswith(str(DEFAULT_PEG_THRESHOLD)):
        peg_threshold = DEFAULT_PEG_THRESHOLD
    elif peg_choice.startswith(str(ALT_PEG_THRESHOLD)):
        peg_threshold = ALT_PEG_THRESHOLD
    else:
        peg_threshold = st.number_input("Custom PEG threshold", value=1.5, step=0.05)

    lookback_years = st.slider("Price history lookback (years)", 5, 10, 10)
    forecast_horizon = st.slider("Forecast horizon (years)", 1, 5, 5)
    sector_key = st.selectbox("Sector (for index-return benchmark)",
                               list(SECTOR_INDEX_TICKERS.keys()), index=0)

    st.divider()
    st.caption(
        "Data is scraped live from screener.in / moneycontrol.com and "
        "yfinance (Yahoo Finance). If a site changes its page layout, a "
        "field may come back empty — you'll get a manual-entry box instead "
        "of a crash. This tool is for research/educational use, not "
        "investment advice; forecasts are a simple trend extrapolation, "
        "not a valuation model."
    )

st.title("📊 Company Valuation Screen & Return Forecast")
company_name = st.text_input("Enter a company name (e.g. 'DLF', 'Godrej Properties')")
run = st.button("Analyze", type="primary")

if "result" not in st.session_state:
    st.session_state.result = None


def manual_number(label, key, help_text=""):
    return st.number_input(label, key=key, value=0.0, help=help_text)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def resolve_and_fetch(name):
    symbol = scraper.resolve_screener_symbol(name)
    if not symbol:
        st.warning(
            f"Couldn't auto-resolve '{name}' to a screener.in symbol "
            "(site may be unreachable or the name didn't match). "
            "Enter the exact NSE symbol instead:"
        )
        symbol = st.text_input("NSE symbol (e.g. DLF, GODREJPROP)", key="manual_symbol")
        if not symbol:
            st.stop()

    overview = scraper.get_overview(symbol)
    peers_df = scraper.get_peer_comparison(symbol)
    pl_df = scraper.get_profit_loss(symbol)
    return symbol, overview, peers_df, pl_df


def get_pe_with_fallback(overview, symbol):
    pe = overview.get("P/E") if overview else None
    if pe is None:
        st.warning(f"P/E for {symbol} didn't come back from screener.in.")
        pe = st.number_input(f"Enter {symbol}'s P/E manually", value=0.0)
        if pe == 0.0:
            st.stop()
    return pe


def get_peer_pe_with_fallback(peers_df, symbol):
    if peers_df is not None and not peers_df.empty:
        return peers_df
    st.warning(
        f"Peer comparison table for {symbol} didn't come back from screener.in. "
        "Enter peer names and P/E ratios manually (comma-separated, same order)."
    )
    names = st.text_input("Peer names, comma-separated", key="manual_peer_names")
    pes = st.text_input("Peer P/E ratios, comma-separated (same order)", key="manual_peer_pes")
    if not names or not pes:
        st.stop()
    name_list = [n.strip() for n in names.split(",")]
    pe_list = [np.nan if p.strip() == "" else float(p) for p in pes.split(",")]
    return pd.DataFrame({"Name": name_list, "P/E": pe_list})


def eps_growth_from_pl(pl_df):
    """Simple CAGR of EPS across the available history, for PEG."""
    if pl_df is None or "EPS" not in pl_df or pl_df["EPS"].dropna().shape[0] < 2:
        return None
    eps = pl_df["EPS"].dropna()
    start, end = eps.iloc[0], eps.iloc[-1]
    n = len(eps) - 1
    if start <= 0 or n <= 0:
        return None
    return ((end / start) ** (1 / n) - 1) * 100  # as a %, matches PEG convention


if run and company_name:
    with st.spinner(f"Looking up {company_name}..."):
        symbol, overview, peers_df, pl_df = resolve_and_fetch(company_name)

    st.header(f"{overview.get('company_name', symbol) if overview else symbol} ({symbol})")

    # ---------------- Step 1-2: P/E vs sector median ----------------
    st.subheader("1-2 · Valuation classification")
    pe = get_pe_with_fallback(overview, symbol)
    peers_df = get_peer_pe_with_fallback(peers_df, symbol)

    peer_pe_list = peers_df["P/E"].dropna().tolist()
    median_pe = valuation.sector_median_pe(peer_pe_list)
    classification = valuation.classify_valuation(pe, median_pe)

    c1, c2, c3 = st.columns(3)
    c1.metric(f"{symbol} P/E", f"{pe:.2f}" if pe else "—")
    c2.metric("Sector median P/E", f"{median_pe:.2f}" if median_pe else "—")
    c3.metric("Classification", classification or "—")

    with st.expander("Peer P/E table used for the median"):
        st.dataframe(peers_df, use_container_width=True)

    # ---------------- Step 3 / 4: PEG or trend filter ----------------
    st.subheader("3-4 · Selection filter")
    decision = None
    reasons = []

    if classification == "Overvalued/Growth":
        eps_growth = eps_growth_from_pl(pl_df)
        if eps_growth is None:
            st.warning("Couldn't compute EPS growth from screener.in's P&L table.")
            eps_growth = st.number_input(
                "Enter EPS growth rate manually (%, e.g. 12.5)", value=0.0
            )
        peg = valuation.compute_peg(pe, eps_growth)
        decision, reason = valuation.evaluate_peg(peg, peg_threshold)
        reasons = [reason]
        st.write(f"**PEG ratio:** {peg:.2f}" if peg is not None else "**PEG ratio:** could not compute")
        st.write(f"**Decision:** {decision} — {reason}")

    elif classification == "Undervalued/Value":
        if pl_df is None or pl_df.empty:
            st.warning("Couldn't fetch the Profit & Loss table from screener.in.")
            st.info("Trend analysis needs multi-year Sales & Net Profit — paste them below "
                    "(oldest to newest, comma-separated).")
            years_in = st.text_input("Years, e.g. FY15,FY16,...,FY24", key="manual_years")
            sales_in = st.text_input("Sales, same order", key="manual_sales")
            profit_in = st.text_input("Net Profit, same order", key="manual_profit")
            if years_in and sales_in and profit_in:
                pl_df = pd.DataFrame({
                    "Year": [y.strip() for y in years_in.split(",")],
                    "Sales": [float(x) for x in sales_in.split(",")],
                    "Net Profit": [float(x) for x in profit_in.split(",")],
                })
            else:
                st.stop()

        trend = valuation.analyze_trend(pl_df)
        decision = trend["decision"]
        reasons = trend.get("reasons", [])
        st.write(f"**Top line trend:** {trend.get('top_line', '—')}")
        st.write(f"**Bottom line trend:** {trend.get('bottom_line', '—')}")
        st.write(f"**Decision:** {decision}")
        with st.expander("Reasoning"):
            for r in reasons:
                st.write(f"- {r}")

        with st.expander("Sales & Net Profit history used"):
            st.dataframe(pl_df, use_container_width=True)

    else:
        st.info("Classification unavailable (likely negative P/E) — this stock is excluded, "
                "same as the workbook excludes negative-P/E names.")

    st.session_state.result = {
        "symbol": symbol, "pe": pe, "median_pe": median_pe,
        "classification": classification, "decision": decision,
        "peers_df": peers_df, "pl_df": pl_df,
    }

    # ---------------- Step 5: sector ratio ranking ----------------
    st.subheader("5 · Sector ratio ranking")
    st.caption(
        "Screens every peer through steps 1-4, then ranks the accepted ones "
        "on Current Ratio, Quick Ratio, Debt/Equity, Interest Coverage, ROE "
        "and Net Profit Margin. This loops over the whole peer list, so it's "
        "a separate button — it's slower and makes more requests."
    )
    if st.button("Run full sector screen & ranking"):
        accepted = []
        progress = st.progress(0.0, text="Screening peers...")
        peer_names = peers_df["Name"].tolist()
        for i, peer_name in enumerate(peer_names):
            progress.progress((i + 1) / len(peer_names), text=f"Screening {peer_name}...")
            peer_symbol = scraper.resolve_screener_symbol(peer_name) or peer_name
            p_overview = scraper.get_overview(peer_symbol)
            p_pe = p_overview.get("P/E") if p_overview else None
            p_class = valuation.classify_valuation(p_pe, median_pe)
            p_decision = None

            if p_class == "Overvalued/Growth":
                p_pl = scraper.get_profit_loss(peer_symbol)
                p_growth = eps_growth_from_pl(p_pl)
                p_peg = valuation.compute_peg(p_pe, p_growth)
                p_decision, _ = valuation.evaluate_peg(p_peg, peg_threshold)
            elif p_class == "Undervalued/Value":
                p_pl = scraper.get_profit_loss(peer_symbol)
                p_trend = valuation.analyze_trend(p_pl)
                p_decision = p_trend["decision"]

            if p_decision == "Accept":
                mc_ratios = scraper.get_moneycontrol_ratios(peer_name)
                if mc_ratios:
                    mc_ratios["Name"] = peer_name
                    accepted.append(mc_ratios)
            scraper.polite_delay(0.5)
        progress.empty()

        if accepted:
            ratio_df = pd.DataFrame(accepted).set_index("Name")
            ranked = ratios_module.rank_stocks(ratio_df)
            st.dataframe(ranked, use_container_width=True)
        else:
            st.warning("No peers were both accepted by the filter and had ratio data available.")

    # ---------------- Steps 6-8: forecasting ----------------
    st.subheader("6-8 · Return forecast")
    if decision != "Accept":
        st.info(
            f"{symbol} did not pass the selection filter above (decision: {decision}). "
            "Forecast shown for reference only — treat with extra caution."
        )

    with st.spinner("Pulling price history and running the forecast..."):
        peer_symbols = [
            scraper.resolve_screener_symbol(n) or n
            for n in peers_df["Name"].tolist()
            if n != symbol
        ][:8]  # cap peer count to keep this responsive
        comp = forecasting.build_return_comparison(
            symbol, peer_symbols, sector_key,
            years=lookback_years, forecast_horizon=forecast_horizon,
        )

    hist = comp["own_price_history"]
    if hist is None or hist.empty:
        st.warning(f"Couldn't pull price history for {symbol} from Yahoo Finance.")
    else:
        forecast, lower, upper = forecasting.forecast_prices(hist, forecast_horizon)

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=hist.index, y=hist.values, name="Historical", line=dict(color="royalblue")))
        if forecast is not None:
            fig.add_trace(go.Scatter(x=forecast.index, y=forecast.values, name="Forecast", line=dict(color="orange", dash="dash")))
            fig.add_trace(go.Scatter(
                x=list(forecast.index) + list(forecast.index[::-1]),
                y=list(upper.values) + list(lower.values[::-1]),
                fill="toself", fillcolor="rgba(255,165,0,0.15)",
                line=dict(color="rgba(255,255,255,0)"), name="95% band", showlegend=True,
            ))
        fig.update_layout(title=f"{symbol} price — history & {forecast_horizon}y forecast",
                           xaxis_title="Date", yaxis_title="Price (₹)", height=450)
        st.plotly_chart(fig, use_container_width=True)

        # ---- Step 6: vs own history ----
        st.markdown("**Step 6 — vs. its own historical return**")
        c1, c2 = st.columns(2)
        c1.metric(f"Historical CAGR ({lookback_years}y)", f"{comp['own_historical_cagr']*100:.1f}%" if comp['own_historical_cagr'] else "—")
        c2.metric(f"Forecast CAGR ({forecast_horizon}y)", f"{comp['own_forecast_cagr']*100:.1f}%" if comp['own_forecast_cagr'] else "—")
        st.write("✅ Beats its own historical return" if comp["beats_own_history"] else "❌ Does not beat its own historical return")

        # ---- Step 7: vs sector & Nifty ----
        st.markdown("**Step 7 — vs. sector & Nifty 50**")
        c1, c2, c3 = st.columns(3)
        c1.metric("Forecast CAGR", f"{comp['own_forecast_cagr']*100:.1f}%" if comp['own_forecast_cagr'] else "—")
        c2.metric(f"Sector ({sector_key}) CAGR", f"{comp['sector_cagr']*100:.1f}%" if comp['sector_cagr'] else "—")
        c3.metric("Nifty 50 CAGR", f"{comp['nifty_cagr']*100:.1f}%" if comp['nifty_cagr'] else "—")
        st.write("✅ Beats sector" if comp["beats_sector"] else "❌ Does not beat sector")
        st.write("✅ Beats Nifty 50" if comp["beats_nifty"] else "❌ Does not beat Nifty 50")

        # ---- Step 8: vs sector leaders ----
        st.markdown("**Step 8 — vs. sector's top performer & Nifty 50**")
        if comp["peer_cagrs"]:
            peer_cagr_df = pd.DataFrame(
                [{"Company": k, f"CAGR ({lookback_years}y)": f"{v*100:.1f}%"} for k, v in
                 sorted(comp["peer_cagrs"].items(), key=lambda kv: -kv[1])]
            )
            st.dataframe(peer_cagr_df, use_container_width=True)
        top_name, top_cagr = comp["top_performer"]
        if top_name:
            st.write(f"Sector's top historical performer: **{top_name}** ({top_cagr*100:.1f}% CAGR)")
            st.write("✅ Forecast beats the sector's top performer" if comp["beats_top_performer"]
                      else "❌ Forecast does not beat the sector's top performer")

elif run and not company_name:
    st.warning("Enter a company name first.")
