from __future__ import annotations

from collections.abc import Collection

import numpy as np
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


def calculate_risk_adjusted_momentum_weights(
    selected: pd.DataFrame,
    prices: pd.DataFrame,
    signal_date: pd.Timestamp,
    annual_trading_days: int = 252,
    window_months: int = 12,
    max_weight: float = 0.08,
) -> pd.DataFrame:
    """Allocate selected stocks by trailing return-to-volatility, using only PIT-known prices."""
    if max_weight <= 0 or max_weight > 1:
        raise ValueError("max_weight must be in (0, 1]")

    signal_date = pd.Timestamp(signal_date).normalize()
    window_start = signal_date - pd.DateOffset(months=window_months)
    result = selected.copy()
    rows = []

    for code in result["stock_code"].astype(str):
        history = prices.loc[
            prices["stock_code"].astype(str).eq(code)
            & prices["date"].ge(window_start)
            & prices["date"].lt(signal_date)
        ].sort_values("date")
        history = history.loc[
            history["adjusted_close_ntd"].notna()
            & history["adjusted_close_ntd"].gt(0)
        ]

        if len(history) < 20:
            annual_return = np.nan
            annual_volatility = np.nan
            score = 0.0
        else:
            closes = history["adjusted_close_ntd"].astype(float)
            daily_returns = closes.pct_change().dropna()
            if len(daily_returns) < 2:
                annual_return = np.nan
                annual_volatility = np.nan
                score = 0.0
            else:
                annual_return = (
                    float(closes.iloc[-1] / closes.iloc[0]) ** (
                        annual_trading_days / len(daily_returns)
                    ) - 1
                )
                annual_volatility = float(
                    daily_returns.std(ddof=1) * np.sqrt(annual_trading_days)
                )
                score = (
                    annual_return / annual_volatility
                    if annual_volatility > 0
                    else 0.0
                )

        rows.append(
            {
                "stock_code": code,
                "risk_adjusted_momentum_score": max(float(score), 0.0),
                "annualized_momentum_return_pct": (
                    annual_return * 100 if pd.notna(annual_return) else np.nan
                ),
                "annualized_volatility_pct": (
                    annual_volatility * 100 if pd.notna(annual_volatility) else np.nan
                ),
            }
        )

    metrics = pd.DataFrame(rows)
    if result.empty:
        return result.assign(
            target_weight=pd.Series(dtype="float64"),
            risk_adjusted_momentum_score=pd.Series(dtype="float64"),
        )
    result["stock_code"] = result["stock_code"].astype(str)
    if "stock_code" not in metrics.columns:
        result["target_weight"] = 1.0 / len(result)
        result["risk_adjusted_momentum_score"] = 0.0
        return result
    result = result.merge(metrics, on="stock_code", how="left")
    score_total = float(result["risk_adjusted_momentum_score"].sum())
    result["target_weight"] = 0.0
    if score_total > 0:
        weights = result["risk_adjusted_momentum_score"] / score_total
        if len(weights) == 0:
            result["target_weight"] = 1.0 / len(result)
        else:
            positive = weights > 0
            zero = ~positive
            final_weights = pd.Series(0.0, index=weights.index)
            positive_count = int(positive.sum())

            if positive_count:
                positive_weights = (
                    weights.loc[positive] / float(weights.loc[positive].sum())
                )
                positive_budget = min(1.0, positive_count * max_weight)
                positive_weights = positive_weights * positive_budget

                for _ in range(positive_count):
                    over = positive_weights > max_weight
                    if not over.any():
                        break
                    excess = float(
                        (positive_weights.loc[over] - max_weight).sum()
                    )
                    positive_weights.loc[over] = max_weight
                    uncapped = ~over
                    uncapped_total = float(
                        positive_weights.loc[uncapped].sum()
                    )
                    if uncapped.any() and uncapped_total > 0:
                        positive_weights.loc[uncapped] += (
                            excess
                            * positive_weights.loc[uncapped]
                            / uncapped_total
                        )
                    else:
                        if uncapped.any():
                            positive_weights.loc[uncapped] = (
                                excess / int(uncapped.sum())
                            )

                final_weights.loc[positive] = positive_weights.clip(
                    upper=max_weight
                )

            residual = max(0.0, 1.0 - float(final_weights.sum()))
            if residual > 0 and int(zero.sum()):
                final_weights.loc[zero] = residual / int(zero.sum())

            weight_total = float(final_weights.sum())
            if weight_total > 0:
                final_weights = final_weights / weight_total
            weights = final_weights
            result["target_weight"] = weights.astype(float)
    else:
        result["target_weight"] = 1.0 / len(result) if len(result) else 0.0

    return result
