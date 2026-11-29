from __future__ import annotations

from collections.abc import Collection

import pandas as pd


VALID_PIT_STATUS = "candidate_valid_pending_TEJ_confirmation"


def calculate_dividend_yield(
    universe: pd.DataFrame,
    dividends: pd.DataFrame,
    signal_date: pd.Timestamp,
    holdings_count: int,
    window_months: int = 12,
    exclude_disputed_years: Collection[tuple[str, int]] = (),
) -> pd.DataFrame:
    """Rank the PIT-known 12-month cash yield; incomplete relevant records are not zero-filled."""
    if holdings_count <= 0:
        raise ValueError("holdings_count must be positive")
    signal_date = pd.Timestamp(signal_date).normalize()
    window_start = signal_date - pd.DateOffset(months=window_months)
    disputed = set(exclude_disputed_years)
    events = dividends.loc[dividends["stock_code"].isin(universe["stock_code"])].copy()

    if disputed:
        disputed_mask = []
        for code, year in zip(events["stock_code"], events["source_fiscal_year"]):
            disputed_mask.append(
                pd.notna(year) and (str(code), int(year)) in disputed
            )
        events = events.loc[~pd.Series(disputed_mask, index=events.index)]

    amount_status = events["dividend_amount_status"].astype("string")
    pit_status = events["announcement_date_status"].astype("string")
    pit_date = events["pit_available_date_candidate"]
    ex_date = events["ex_date"]

    valid_pit = pit_status.eq(VALID_PIT_STATUS) & pit_date.notna()
    usable_window = valid_pit & pit_date.gt(window_start) & pit_date.lt(signal_date)
    unknown_pit_in_window = (
        amount_status.isin(["positive", "missing"])
        & ~valid_pit
        & ex_date.ge(window_start)
        & ex_date.le(signal_date)
    )
    missing_amount_in_window = (
        amount_status.eq("missing")
        & valid_pit
        & pit_date.gt(window_start)
        & pit_date.lt(signal_date)
    )
    events["usable_amount"] = events["cash_dividend_ntd_per_share"].where(
        usable_window & amount_status.eq("positive")
    )
    sums = events.groupby("stock_code", observed=True)["usable_amount"].sum(min_count=1)
    incomplete_codes = set(
        events.loc[unknown_pit_in_window | missing_amount_in_window, "stock_code"].astype(str)
    )

    result = universe.copy()
    result["cash_dividend_12m_ntd"] = (
        result["stock_code"].map(sums).fillna(pd.NA).astype("Float64")
    )
    result["trailing_dividend_yield"] = (
        result["cash_dividend_12m_ntd"] / result["unadjusted_close_ntd"]
    )
    result["dividend_data_status"] = "no_verified_positive_dividend"
    result.loc[result["cash_dividend_12m_ntd"].notna(), "dividend_data_status"] = "complete"
    result.loc[
        result["stock_code"].astype(str).isin(incomplete_codes), "dividend_data_status"
    ] = "incomplete_pit_or_amount"

    eligible = (
        result["dividend_data_status"].eq("complete")
        & result["trailing_dividend_yield"].gt(0)
        & result["trailing_dividend_yield"].notna()
    )
    result["selected"] = False
    ranked = result.loc[eligible].sort_values(
        ["trailing_dividend_yield", "stock_code"],
        ascending=[False, True],
        kind="stable",
    )
    selected_index = ranked.head(holdings_count).index
    result.loc[selected_index, "selected"] = True
    selected_yield_sum = result.loc[selected_index, "trailing_dividend_yield"].sum()
    result["target_weight"] = 0.0
    if selected_yield_sum > 0:
        result.loc[selected_index, "target_weight"] = (
            result.loc[selected_index, "trailing_dividend_yield"] / selected_yield_sum
        )
    result["signal_date"] = signal_date
    result["window_start"] = window_start
    return result.sort_values(
        ["selected", "trailing_dividend_yield", "stock_code"],
        ascending=[False, False, True],
        kind="stable",
    ).reset_index(drop=True)
