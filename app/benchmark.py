from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


PENDING = "待確認"


def build_exploratory_comparison(
    runs: list[Any],
    benchmark: pd.DataFrame,
    initial_capital: float,
) -> pd.DataFrame:
    """Create an explicitly exploratory, unverified benchmark comparison."""
    rows = []
    for run in runs:
        daily = run.daily_values.sort_values("date").copy()
        start = pd.Timestamp(daily["date"].iloc[0])
        end = pd.Timestamp(daily["date"].iloc[-1])
        aligned = daily.merge(
            benchmark[["date", "reported_return_pct"]],
            on="date",
            how="left",
            validate="one_to_one",
        )
        compared = aligned.loc[
            aligned["date"].gt(start)
            & aligned["daily_return_pct"].notna()
            & aligned["reported_return_pct"].notna()
        ]

        strategy_total = (
            float(daily["portfolio_value_ntd"].iloc[-1]) / float(initial_capital) - 1
        ) * 100
        benchmark_return = aligned["reported_return_pct"].astype(float)
        if len(compared):
            benchmark_total = (
                float(np.prod(1 + benchmark_return.loc[compared.index].to_numpy() / 100)) - 1
            ) * 100
        else:
            benchmark_total = np.nan

        active_returns = (
            compared["daily_return_pct"].astype(float)
            - compared["reported_return_pct"].astype(float)
        )
        rows.append(
            {
                "variant": run.variant,
                "strategy_start_date": start.date().isoformat(),
                "strategy_end_date": end.date().isoformat(),
                "strategy_exploratory_total_return_pct": strategy_total,
                "0056_exploratory_total_return_pct": benchmark_total,
                "strategy_minus_0056_exploratory_return_pct": (
                    strategy_total - benchmark_total
                    if pd.notna(benchmark_total)
                    else np.nan
                ),
                "aligned_exploratory_observation_count": len(compared),
                "active_return_mean_pct": (
                    float(active_returns.mean()) if len(active_returns) else np.nan
                ),
                "status": "探索性；0056 報酬口徑、個股調整價及含息定義仍未核實",
            }
        )
    return pd.DataFrame(rows)


def build_formal_comparison(
    runs: list[Any],
    benchmark: pd.DataFrame,
    definitions_confirmed: bool,
    initial_capital: float,
    annual_trading_days: int = 252,
) -> pd.DataFrame:
    """Create a gated, date-aligned formal 0056 return/active-risk comparison."""
    rows = []
    for run in runs:
        daily = run.daily_values.sort_values("date").copy()
        start = pd.Timestamp(daily["date"].iloc[0])
        end = pd.Timestamp(daily["date"].iloc[-1])
        row = {
            "variant": run.variant,
            "strategy_start_date": start.date().isoformat(),
            "strategy_end_date": end.date().isoformat(),
            "strategy_formal_total_return_pct": PENDING,
            "0056_total_return_pct": PENDING,
            "strategy_minus_0056_return_pct": PENDING,
            "daily_tracking_error_pct": PENDING,
            "annualized_tracking_error_pct": PENDING,
            "status": "待 TEJ Pro 確認股價調整及兩邊報酬含息定義",
        }
        if definitions_confirmed:
            ordered_benchmark = benchmark.sort_values("date")
            aligned = daily.merge(
                ordered_benchmark[["date", "reported_return_pct"]],
                on="date",
                how="left",
                validate="one_to_one",
            )
            if aligned["reported_return_pct"].isna().any():
                missing_dates = aligned.loc[
                    aligned["reported_return_pct"].isna(), "date"
                ].dt.strftime("%Y-%m-%d").tolist()
                raise ValueError(
                    f"Missing confirmed 0056 returns for {run.variant}: {missing_dates[:5]}"
                )
            if aligned["daily_return_pct"].isna().any():
                raise ValueError(
                    f"Cannot formally compare {run.variant}: strategy has unknown daily returns"
                )

            strategy_total = (
                float(daily["portfolio_value_ntd"].iloc[-1]) / float(initial_capital) - 1
            ) * 100
            benchmark_returns = aligned.loc[
                aligned["date"].gt(start), "reported_return_pct"
            ].astype(float)
            benchmark_total = (
                float(np.prod(1 + benchmark_returns.to_numpy() / 100)) - 1
            ) * 100
            compared = aligned.loc[aligned["date"].gt(start)]
            active_returns_pct = (
                compared["daily_return_pct"].astype(float)
                - compared["reported_return_pct"].astype(float)
            )
            daily_tracking_error = (
                float(active_returns_pct.std(ddof=1))
                if len(active_returns_pct) > 1
                else float("nan")
            )
            annualized_tracking_error = (
                daily_tracking_error * float(np.sqrt(annual_trading_days))
            )
            row.update(
                {
                    "strategy_formal_total_return_pct": strategy_total,
                    "0056_total_return_pct": benchmark_total,
                    "strategy_minus_0056_return_pct": strategy_total - benchmark_total,
                    "daily_tracking_error_pct": daily_tracking_error,
                    "annualized_tracking_error_pct": annualized_tracking_error,
                    "status": "依已確認報酬口徑計算",
                }
            )
        rows.append(row)
    return pd.DataFrame(rows)
