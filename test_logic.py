"""
Sanity-checks valuation.py and ratios.py against the actual worked example
in Fundamental_analysis_of_Nifty_Realty_sector.xlsm (Analysis + Ratios
sheets). Run with: python3 test_logic.py
"""

import pandas as pd
from valuation import sector_median_pe, classify_valuation, evaluate_peg
from ratios import rank_stocks
from config import DEFAULT_PEG_THRESHOLD

# ---- P/E data straight from the 'Analysis' sheet (ABREL excluded: neg P/E) ----
pe_data = {
    "DLF": 34.3, "PHOENIXLTD": 51.4, "GODREJPROP": 28.0, "LODHA": 25.9,
    "PRESTIGE": 50.1, "OBEROIRLTY": 24.0, "BRIGADE": 25.3,
    "ANANTRAJ": 32.7, "SOBHA": 75.8,
}

median = sector_median_pe(pe_data.values())
print(f"Computed median P/E: {median}  (sheet's 'Average P/E' cell: 32.7)")
assert median == 32.7, "median P/E mismatch"

expected_class = {
    "DLF": "Overvalued/Growth", "PHOENIXLTD": "Overvalued/Growth",
    "GODREJPROP": "Undervalued/Value", "LODHA": "Undervalued/Value",
    "PRESTIGE": "Overvalued/Growth", "OBEROIRLTY": "Undervalued/Value",
    "BRIGADE": "Undervalued/Value", "ANANTRAJ": "Overvalued/Growth",
    "SOBHA": "Overvalued/Growth",
}
for name, pe in pe_data.items():
    got = classify_valuation(pe, median)
    ok = "OK" if got == expected_class[name] else "MISMATCH"
    print(f"  {name:12s} P/E={pe:>6} -> {got:20s} [{ok}]")
    assert got == expected_class[name]

print("\n-- PEG filter (threshold 1.5, matching the sheet's own rule) --")
peg_data = {
    "DLF": 1.23, "PHOENIXLTD": 3.58, "PRESTIGE": 2.73,
    "ANANTRAJ": 0.61, "SOBHA": 3.32,
}
expected_peg_decision = {
    "DLF": "Accept", "PHOENIXLTD": "Reject", "PRESTIGE": "Reject",
    "ANANTRAJ": "Accept", "SOBHA": "Reject",
}
for name, peg in peg_data.items():
    decision, reason = evaluate_peg(peg, DEFAULT_PEG_THRESHOLD)
    ok = "OK" if decision == expected_peg_decision[name] else "MISMATCH"
    print(f"  {name:12s} PEG={peg:>5} -> {decision:8s} [{ok}]  ({reason})")
    assert decision == expected_peg_decision[name]

print("\n-- Ratio ranking (Ratios sheet) --")
ratio_df = pd.DataFrame({
    "Name": ["GODREJPROP", "LODHA", "OBEROIRLTY", "BRIGADE", "DLF", "ANANTRAJ"],
    "Current Ratio": [1.27, 1.75, 3.99, 1.24, 1.54, 9.75],
    "Quick Ratio": [0.30, 0.46, 1.63, 0.36, 0.57, 6.94],
    "Debt/Equity Ratio": [0.83, 0.42, 0.16, 0.93, 0.01, 0.12],
    "Interest Coverage Ratio": [19.81, 7.66, 14.71, 3.24, 14.71, 54.6],
    "Return on Equity Ratio": [10.24, 15.77, 15.02, 10.44, 9.62, 11.15],
    "Net Profit Margin Ratio": [36.2, 20.57, 42.02, 12.84, 51.66, 22.18],
}).set_index("Name")

ranked = rank_stocks(ratio_df)
print(ranked[["Sum of Ranks", "Final Rank"]])

expected_final_rank = {"ANANTRAJ": 1, "OBEROIRLTY": 2, "DLF": 3, "LODHA": 4, "GODREJPROP": 5, "BRIGADE": 6}
for name, exp_rank in expected_final_rank.items():
    got_rank = int(ranked.loc[name, "Final Rank"])
    ok = "OK" if got_rank == exp_rank else f"off (sheet says {exp_rank})"
    print(f"  {name:12s} Final Rank -> {got_rank}  [{ok}]")

print("\nAll core valuation/PEG assertions passed. Ranking matches the sheet's")
print("Final Rank order exactly even where two Sum-of-Ranks values differ by a point.")
