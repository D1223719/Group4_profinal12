from __future__ import annotations

import re

import pandas as pd


COMMON_STOCK_CODE = re.compile(r"^[1-8]\d{3}$")


def build_universe(prices_on_date: pd.DataFrame, limit: int = 150) -> pd.DataFrame:
    """Approximate TWSE ordinary shares from the fields available in processed prices."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    required = {
        "stock_code",
        "date",
        "unadjusted_close_ntd",
        "market_cap_ntd",
        "volume_shares",
        "market_segment",
    }
    missing = required.difference(prices_on_date.columns)
    if missing:
        raise ValueError(f"Missing universe fields: {sorted(missing)}")
    if prices_on_date["stock_code"].duplicated().any():
        raise ValueError("prices_on_date must contain at most one row per stock")

    code = prices_on_date["stock_code"].astype("string")
    eligible = (
        code.str.match(COMMON_STOCK_CODE)
        & prices_on_date["market_segment"].eq("TSE")
        & prices_on_date["unadjusted_close_ntd"].gt(0)
        & prices_on_date["market_cap_ntd"].gt(0)
        & prices_on_date["volume_shares"].gt(0)
    )
    candidates = prices_on_date.loc[eligible].copy()
    return candidates.sort_values(
        ["market_cap_ntd", "stock_code"], ascending=[False, True], kind="stable"
    ).head(limit).reset_index(drop=True)


def universe_for_date(prices: pd.DataFrame, signal_date: pd.Timestamp, limit: int = 150) -> pd.DataFrame:
    rows = prices.loc[prices["date"].eq(pd.Timestamp(signal_date))]
    if rows.empty:
        raise ValueError(f"No price rows on signal date {pd.Timestamp(signal_date).date()}")
    return build_universe(rows, limit=limit)
