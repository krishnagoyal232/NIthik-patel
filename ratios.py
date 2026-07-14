"""
Step 5: ratio analysis and ranking across the accepted (selected) stocks.

Matches the 'Ratios' sheet: six ratios, each dense-ranked 1 (best) upward,
ranks summed per company, lowest sum = Final Rank 1.

Note: reproducing the workbook's Ratios sheet with this exact method
reproduces 5 of its 6 'Sum of Ranks' values exactly (GODREJPROP, OBEROIRLTY,
DLF, ANANTRAJ, BRIGADE); LODHA is off by 1, which looks like a small
manual/arithmetic slip in the original sheet rather than a different rule
(the sheet has several typos elsewhere too). Either way the Final Rank
order (1 through 6) matches the sheet exactly -- see test_logic.py.
"""

import pandas as pd

from config import RATIO_DIRECTIONS


def rank_stocks(ratio_df):
    """
    ratio_df: DataFrame indexed/keyed by company Name, with columns matching
    RATIO_DIRECTIONS keys.
    Returns the same DataFrame with a rank_<ratio> column per ratio, plus
    'Sum of Ranks' and 'Final Rank' columns.
    """
    df = ratio_df.copy()

    for ratio, higher_is_better in RATIO_DIRECTIONS.items():
        if ratio not in df.columns:
            continue
        ascending = not higher_is_better
        df[f"rank_{ratio}"] = df[ratio].rank(method="dense", ascending=ascending)

    rank_cols = [c for c in df.columns if c.startswith("rank_")]
    df["Sum of Ranks"] = df[rank_cols].sum(axis=1)
    df["Final Rank"] = df["Sum of Ranks"].rank(method="dense", ascending=True).astype(int)
    df = df.sort_values("Final Rank")
    return df
