from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from app.signal_dividend_yield import (
    calculate_dividend_yield,
    calculate_risk_adjusted_momentum_weights,
)
from app.universe_builder import universe_for_date


@dataclass
class StrategyRun:
    variant: str
    daily_values: pd.DataFrame
    rebalance_events: pd.DataFrame
    rebalance_holdings: pd.DataFrame
    held_codes_by_day: dict[pd.Timestamp, set[str]]
    weights_by_day: dict[pd.Timestamp, dict[str, float]]
    signal_diagnostics: pd.DataFrame


def load_config(path: Path) -> dict[str, Any]:
    import json

    with path.open(encoding="utf-8") as handle:
        config = json.load(handle)
    if config["initial_capital_ntd"] <= 0:
        raise ValueError("initial_capital_ntd must be positive")
    if config["commission_rate"] < 0 or config["sell_tax_rate"] < 0:
        raise ValueError("transaction rates cannot be negative")
    if config["slippage_bps_per_side"] < 0:
        raise ValueError("slippage_bps_per_side cannot be negative")
    return config


def rebalance_schedule(
    calendar: pd.DatetimeIndex, start_date: pd.Timestamp, end_date: pd.Timestamp
) -> list[dict[str, pd.Timestamp]]:
    start_date = pd.Timestamp(start_date).normalize()
    end_date = pd.Timestamp(end_date).normalize()
    dates = pd.DatetimeIndex(calendar).sort_values().unique()
    schedule: list[dict[str, pd.Timestamp]] = []
    first_month = pd.Timestamp("2017-12-01")
    for year in range(first_month.year, end_date.year + 1):
        for month in (6, 12):
            month_start = pd.Timestamp(year=year, month=month, day=1)
            if year == 2017 and month != 12:
                continue
            if month_start > end_date:
                continue
            month_end = month_start + pd.offsets.MonthEnd(0)
            eligible_signal_dates = dates[dates <= month_end]
            eligible_signal_dates = eligible_signal_dates[eligible_signal_dates >= first_month]
            if eligible_signal_dates.empty:
                continue
            signal_date = eligible_signal_dates[-1]
            execution_dates = dates[dates > signal_date]
            if execution_dates.empty:
                continue
            execution_date = execution_dates[0]
            if execution_date < start_date or execution_date > end_date:
                continue
            if schedule and schedule[-1]["signal_date"] == signal_date:
                continue
            schedule.append(
                {"signal_date": signal_date, "execution_date": execution_date}
            )
    return schedule


def _holdings_count(variant: str, signal_date: pd.Timestamp, config: dict[str, Any]) -> int:
    if variant == "SINGLE":
        return int(config["single_holdings_count"])
    strategy = variant.split("_", maxsplit=1)[0]
    if strategy == "V1":
        return int(config["v1_holdings_count"])
    if strategy == "V2":
        cutoff = pd.Timestamp("2022-12-01")
        return int(
            config["v2_holdings_before_2022_12"]
            if signal_date < cutoff
            else config["v2_holdings_from_2022_12"]
        )
    raise ValueError(f"Unknown strategy variant: {variant}")


def _build_signals(
    prices: pd.DataFrame,
    dividends: pd.DataFrame,
    schedule: list[dict[str, pd.Timestamp]],
    variant: str,
    config: dict[str, Any],
    disputed_keys: set[tuple[str, int]],
) -> tuple[dict[pd.Timestamp, dict[str, float]], dict[pd.Timestamp, pd.DataFrame], pd.DataFrame]:
    targets: dict[pd.Timestamp, dict[str, float]] = {}
    selected_tables: dict[pd.Timestamp, pd.DataFrame] = {}
    diagnostics = []
    for item in schedule:
        signal_date = item["signal_date"]
        universe = universe_for_date(
            prices, signal_date, limit=int(config["market_cap_universe_size"])
        )
        count = _holdings_count(variant, signal_date, config)
        signals = calculate_dividend_yield(
            universe,
            dividends,
            signal_date,
            count,
            window_months=int(config["window_months"]),
        )
        sensitivity = calculate_dividend_yield(
            universe,
            dividends,
            signal_date,
            count,
            window_months=int(config["window_months"]),
            exclude_disputed_years=disputed_keys,
        )
        selected = signals.loc[signals["selected"]].copy()
        if variant == "SINGLE":
            selected = calculate_risk_adjusted_momentum_weights(
                selected,
                prices,
                signal_date,
                annual_trading_days=int(config["annual_trading_days"]),
                window_months=int(config["momentum_window_months"]),
                max_weight=float(config["single_max_weight"]),
            )
        selected_sensitivity = sensitivity.loc[sensitivity["selected"]]
        selected_codes = set(selected["stock_code"].astype(str))
        sensitivity_codes = set(selected_sensitivity["stock_code"].astype(str))
        targets[item["execution_date"]] = {
            str(row.stock_code): float(row.target_weight)
            for row in selected.itertuples(index=False)
        }
        selected_tables[item["execution_date"]] = selected
        top_codes = set(universe["stock_code"].astype(str))
        disputed_codes = {code for code, _ in disputed_keys}
        eligible_codes = set(
            signals.loc[signals["trailing_dividend_yield"].gt(0), "stock_code"].astype(str)
        )
        window_start = signal_date - pd.DateOffset(
            months=int(config["window_months"])
        )
        disputed_event_mask = []
        for code, year, status, pit_date in zip(
            dividends["stock_code"],
            dividends["source_fiscal_year"],
            dividends["dividend_amount_status"],
            dividends["pit_available_date_candidate"],
        ):
            disputed_event_mask.append(
                pd.notna(year)
                and (str(code), int(year)) in disputed_keys
                and status == "positive"
                and pd.notna(pit_date)
                and pit_date > window_start
                and pit_date < signal_date
            )
        disputed_events = dividends.loc[disputed_event_mask]
        diagnostics.append(
            {
                "variant": variant,
                "signal_date": signal_date,
                "execution_date": item["execution_date"],
                "universe_count": len(universe),
                "requested_holdings": count,
                "selected_count": len(selected),
                "selected_weight_sum": float(selected["target_weight"].sum()),
                "disputed_codes_in_top150": len(top_codes & disputed_codes),
                "disputed_codes_with_positive_yield": len(eligible_codes & disputed_codes),
                "disputed_codes_selected": len(selected_codes & disputed_codes),
                "disputed_selected_codes": ",".join(sorted(selected_codes & disputed_codes)),
                "disputed_usable_event_count": len(disputed_events),
                "disputed_usable_codes": ",".join(
                    sorted(disputed_events["stock_code"].astype(str).unique())
                ),
                "selected_set_changes_if_disputes_excluded": selected_codes != sensitivity_codes,
                "selected_code_difference_count": len(selected_codes.symmetric_difference(sensitivity_codes)),
            }
        )
    return targets, selected_tables, pd.DataFrame(diagnostics)


def run_strategy(
    prices: pd.DataFrame,
    dividends: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    config: dict[str, Any],
    variant: str,
    disputed_keys: set[tuple[str, int]],
) -> StrategyRun:
    schedule = rebalance_schedule(
        calendar,
        pd.Timestamp(config["start_date"]),
        pd.Timestamp(config["end_date"]),
    )
    if not schedule:
        raise ValueError("No rebalance execution dates fall within the requested period")
    targets, selected_tables, signal_diagnostics = _build_signals(
        prices, dividends, schedule, variant, config, disputed_keys
    )
    first_execution = schedule[0]["execution_date"]
    dates = pd.DatetimeIndex(calendar).sort_values().unique()
    dates = dates[(dates >= first_execution) & (dates <= pd.Timestamp(config["end_date"]))]
    price_by_day = {
        date: group.set_index("stock_code", drop=True)
        for date, group in prices.loc[prices["date"].isin(dates)].groupby("date", sort=True)
    }

    positions: dict[str, float] = {}
    cash_weight = 1.0
    last_adjusted_close: dict[str, float] = {}
    last_seen_date: dict[str, pd.Timestamp] = {}
    nav = float(config["initial_capital_ntd"])
    commission = float(config["commission_rate"])
    sell_tax = float(config["sell_tax_rate"])
    slippage = float(config["slippage_bps_per_side"]) / 10000
    daily_rows = []
    event_rows = []
    holding_rows = []
    held_codes_by_day: dict[pd.Timestamp, set[str]] = {}
    weights_by_day: dict[pd.Timestamp, dict[str, float]] = {}
    previous_date: pd.Timestamp | None = None

    for date in dates:
        current = price_by_day.get(date)
        if current is None:
            current = pd.DataFrame()
        current_positions: dict[str, float] = {}
        current_cash_value = nav * cash_weight
        stale_codes: list[str] = []
        stale_value = 0.0

        for code, weight in positions.items():
            prior_value = nav * weight
            if code in current.index:
                quote = current.loc[code]
                adjusted_close = quote["adjusted_close_ntd"]
                prior_close = last_adjusted_close.get(code)
                prior_quote_date = last_seen_date.get(code)
                if pd.notna(adjusted_close) and adjusted_close > 0 and prior_close and prior_close > 0:
                    current_value = prior_value * float(adjusted_close) / prior_close
                    if previous_date is not None and prior_quote_date != previous_date:
                        stale_codes.append(code)
                else:
                    current_value = prior_value
                    stale_codes.append(code)
            else:
                current_value = prior_value
                stale_codes.append(code)
            current_positions[code] = current_value
            if code in stale_codes:
                stale_value += current_value

        nav_before_trade = sum(current_positions.values()) + current_cash_value
        if nav_before_trade <= 0:
            raise RuntimeError(f"Portfolio value became non-positive on {date.date()}")
        pretrade_weights = {
            code: value / nav_before_trade for code, value in current_positions.items()
        }
        transaction_cost = 0.0
        commission_cost = 0.0
        sell_tax_cost = 0.0
        slippage_cost = 0.0
        buy_notional = 0.0
        sell_notional = 0.0
        unfilled_codes: set[str] = set()

        if date in targets:
            target = targets[date]
            tradable_targets: dict[str, float] = {}
            for code, target_weight in target.items():
                can_trade = False
                if code in current.index:
                    quote = current.loc[code]
                    can_trade = (
                        pd.notna(quote["unadjusted_close_ntd"])
                        and quote["unadjusted_close_ntd"] > 0
                        and pd.notna(quote["volume_shares"])
                        and quote["volume_shares"] > 0
                        and quote["market_segment"] == "TSE"
                    )
                if can_trade:
                    tradable_targets[code] = target_weight
                else:
                    unfilled_codes.add(code)

            frozen = {
                code: weight
                for code, weight in pretrade_weights.items()
                if code not in current.index
                or pd.isna(current.loc[code, "volume_shares"])
                or current.loc[code, "volume_shares"] <= 0
                or pd.isna(current.loc[code, "unadjusted_close_ntd"])
                or current.loc[code, "unadjusted_close_ntd"] <= 0
                or current.loc[code, "market_segment"] != "TSE"
            }
            frozen_weight = sum(frozen.values())
            remaining_weight = max(0.0, 1.0 - frozen_weight)
            tradable_target_sum = sum(tradable_targets.values())
            posttrade_positions = dict(frozen)
            if tradable_target_sum > 0:
                for code, target_weight in tradable_targets.items():
                    posttrade_positions[code] = (
                        remaining_weight * target_weight / tradable_target_sum
                    )
            posttrade_cash = max(0.0, 1.0 - sum(posttrade_positions.values()))
            all_codes = set(pretrade_weights) | set(posttrade_positions)
            for code in all_codes:
                delta_weight = posttrade_positions.get(code, 0.0) - pretrade_weights.get(code, 0.0)
                notional = abs(delta_weight) * nav_before_trade
                if delta_weight > 0:
                    buy_notional += notional
                    commission_cost += notional * commission
                    slippage_cost += notional * slippage
                elif delta_weight < 0:
                    sell_notional += notional
                    commission_cost += notional * commission
                    sell_tax_cost += notional * sell_tax
                    slippage_cost += notional * slippage
            transaction_cost = commission_cost + sell_tax_cost + slippage_cost
            turnover_gross = buy_notional + sell_notional
            nav = nav_before_trade - transaction_cost
            if not abs((nav_before_trade - nav) - transaction_cost) < 1e-8:
                raise RuntimeError(f"Transaction costs were not deducted correctly on {date.date()}")
            if nav <= 0:
                raise RuntimeError(f"Transaction costs exhausted portfolio value on {date.date()}")
            positions = posttrade_positions
            cash_weight = posttrade_cash

            event_rows.append(
                {
                    "variant": variant,
                    "signal_date": next(
                        item["signal_date"] for item in schedule if item["execution_date"] == date
                    ),
                    "execution_date": date,
                    "selected_count": len(target),
                    "filled_count": len(tradable_targets),
                    "unfilled_target_count": len(unfilled_codes),
                    "unfilled_target_codes": ",".join(sorted(unfilled_codes)),
                    "frozen_holding_count": len(frozen),
                    "buy_notional_ntd": buy_notional,
                    "sell_notional_ntd": sell_notional,
                    "buy_turnover_pct": buy_notional / nav_before_trade * 100,
                    "sell_turnover_pct": sell_notional / nav_before_trade * 100,
                    "one_way_turnover_pct": turnover_gross / (2 * nav_before_trade) * 100,
                    "gross_turnover_pct": turnover_gross / nav_before_trade * 100,
                    "transaction_cost_ntd": transaction_cost,
                    "commission_cost_ntd": commission_cost,
                    "sell_tax_cost_ntd": sell_tax_cost,
                    "slippage_cost_ntd": slippage_cost,
                    "nav_before_trade_ntd": nav_before_trade,
                    "nav_after_trade_ntd": nav,
                }
            )

            selected = selected_tables[date]
            for code in sorted(set(target) | set(pretrade_weights) | set(unfilled_codes)):
                selected_row = selected.loc[selected["stock_code"].astype(str).eq(code)]
                target_weight = target.get(code, 0.0)
                if code in unfilled_codes:
                    execution_status = "not_filled_no_tradable_quote"
                elif code in frozen:
                    execution_status = "existing_position_frozen"
                elif code in target:
                    execution_status = "filled"
                else:
                    execution_status = "sold_or_no_longer_selected"
                holding_rows.append(
                    {
                        "variant": variant,
                        "signal_date": next(
                            item["signal_date"] for item in schedule if item["execution_date"] == date
                        ),
                        "execution_date": date,
                        "stock_code": code,
                        "selected_target_weight": target_weight,
                        "post_execution_weight": positions.get(code, 0.0),
                        "trailing_dividend_yield": (
                            float(selected_row.iloc[0]["trailing_dividend_yield"])
                            if not selected_row.empty
                            else pd.NA
                        ),
                        "execution_status": execution_status,
                    }
                )
        else:
            nav = nav_before_trade
            positions = {
                code: value / nav_before_trade for code, value in current_positions.items()
            }
            cash_weight = current_cash_value / nav_before_trade

        # The adjusted close is used only as an explicitly unconfirmed total-return proxy.
        if current is not None and not current.empty:
            for code, quote in current.iterrows():
                adjusted_close = quote["adjusted_close_ntd"]
                if pd.notna(adjusted_close) and adjusted_close > 0:
                    last_adjusted_close[str(code)] = float(adjusted_close)
                    last_seen_date[str(code)] = date

        stale_exposure = stale_value / nav_before_trade if stale_codes else 0.0
        daily_return = (nav / (daily_rows[-1]["portfolio_value_ntd"] if daily_rows else float(config["initial_capital_ntd"])) - 1) * 100
        if stale_codes:
            daily_return = pd.NA
        daily_rows.append(
            {
                "variant": variant,
                "date": date,
                "portfolio_value_ntd": nav,
                "daily_return_pct": daily_return,
                "cash_weight_pct": cash_weight * 100,
                "stale_holding_count": len(set(stale_codes)),
                "stale_exposure_pct": stale_exposure * 100,
                "transaction_cost_ntd": transaction_cost,
                "commission_cost_ntd": commission_cost,
                "sell_tax_cost_ntd": sell_tax_cost,
                "slippage_cost_ntd": slippage_cost,
            }
        )
        held_codes_by_day[date] = {code for code, weight in positions.items() if weight > 1e-12}
        weights_by_day[date] = dict(positions)
        previous_date = date

    return StrategyRun(
        variant=variant,
        daily_values=pd.DataFrame(daily_rows),
        rebalance_events=pd.DataFrame(event_rows),
        rebalance_holdings=pd.DataFrame(holding_rows),
        held_codes_by_day=held_codes_by_day,
        weights_by_day=weights_by_day,
        signal_diagnostics=signal_diagnostics,
    )


def performance_metrics(daily: pd.DataFrame, config: dict[str, Any]) -> dict[str, float | int]:
    if daily.empty:
        raise ValueError("Cannot calculate performance from an empty daily NAV series")
    nav = daily["portfolio_value_ntd"].astype(float)
    first_value = float(config["initial_capital_ntd"])
    final_value = float(nav.iloc[-1])
    elapsed_days = max(1, (pd.Timestamp(daily["date"].iloc[-1]) - pd.Timestamp(daily["date"].iloc[0])).days + 1)
    daily_returns = pd.to_numeric(daily["daily_return_pct"], errors="coerce").dropna() / 100
    volatility = float(daily_returns.std(ddof=1) * config["annual_trading_days"] ** 0.5) if len(daily_returns) > 1 else float("nan")
    daily_rf = (1 + float(config["risk_free_rate_annual"])) ** (1 / config["annual_trading_days"]) - 1
    excess = daily_returns - daily_rf
    sharpe = (
        float(excess.mean() / daily_returns.std(ddof=1) * config["annual_trading_days"] ** 0.5)
        if len(daily_returns) > 1 and daily_returns.std(ddof=1) > 0
        else float("nan")
    )
    running_peak = nav.cummax().clip(lower=first_value)
    drawdown = nav / running_peak - 1
    return {
        "initial_value_ntd": first_value,
        "final_value_ntd": final_value,
        "total_return_pct": (final_value / first_value - 1) * 100,
        "cagr_pct": ((final_value / first_value) ** (365.25 / elapsed_days) - 1) * 100,
        "annualized_volatility_pct": volatility * 100,
        "max_drawdown_pct": float(drawdown.min() * 100),
        "sharpe_ratio": sharpe,
        "valid_daily_return_count": int(daily_returns.size),
        "stale_mark_days": int(daily["stale_holding_count"].gt(0).sum()),
        "stale_return_observations": int(daily["daily_return_pct"].isna().sum()),
    }


def annual_returns(daily: pd.DataFrame, initial_capital: float) -> pd.DataFrame:
    ordered = daily.sort_values("date")
    year_end = ordered.groupby(ordered["date"].dt.year, sort=True).tail(1).copy()
    rows = []
    previous_value = float(initial_capital)
    for row in year_end.itertuples(index=False):
        value = float(row.portfolio_value_ntd)
        rows.append(
            {
                "variant": row.variant,
                "year": int(row.date.year),
                "year_end_value_ntd": value,
                "annual_return_pct": (value / previous_value - 1) * 100,
            }
        )
        previous_value = value
    return pd.DataFrame(rows)


def equity_curve(daily: pd.DataFrame, initial_capital: float) -> pd.DataFrame:
    curve = daily[["variant", "date", "portfolio_value_ntd"]].copy()
    curve["cumulative_return_pct"] = (
        curve["portfolio_value_ntd"] / float(initial_capital) - 1
    ) * 100
    curve["drawdown_pct"] = (
        curve["portfolio_value_ntd"]
        / curve["portfolio_value_ntd"].cummax().clip(lower=float(initial_capital))
        - 1
    ) * 100
    return curve


def turnover_summary(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return pd.DataFrame()
    summary = events.groupby("variant", sort=True).agg(
        rebalance_count=("execution_date", "count"),
        mean_one_way_turnover_pct=("one_way_turnover_pct", "mean"),
        mean_gross_turnover_pct=("gross_turnover_pct", "mean"),
        mean_buy_turnover_pct=("buy_turnover_pct", "mean"),
        mean_sell_turnover_pct=("sell_turnover_pct", "mean"),
        total_buy_notional_ntd=("buy_notional_ntd", "sum"),
        total_sell_notional_ntd=("sell_notional_ntd", "sum"),
        total_transaction_cost_ntd=("transaction_cost_ntd", "sum"),
        total_commission_cost_ntd=("commission_cost_ntd", "sum"),
        total_sell_tax_cost_ntd=("sell_tax_cost_ntd", "sum"),
        total_slippage_cost_ntd=("slippage_cost_ntd", "sum"),
    ).reset_index()
    summary["total_gross_turnover_ntd"] = (
        summary["total_buy_notional_ntd"] + summary["total_sell_notional_ntd"]
    )
    return summary


def compare_holdings_overlap(
    run: StrategyRun,
    holdings: pd.DataFrame,
    calendar: pd.DatetimeIndex,
) -> pd.DataFrame:
    rows = []
    strategy_dates = sorted(run.held_codes_by_day)
    if not strategy_dates:
        return pd.DataFrame()
    for month, snapshot in holdings.groupby("snapshot_month", sort=True):
        period = pd.Period(str(month), freq="M")
        month_end = period.end_time.normalize()
        available = [date for date in strategy_dates if date <= month_end]
        signal_snapshot = snapshot["stock_code"].astype(str).str.strip()
        snapshot_codes = set(signal_snapshot)
        if not available or not snapshot_codes:
            continue
        strategy_date = available[-1]
        held = run.held_codes_by_day[strategy_date]
        intersection = len(held & snapshot_codes)
        union = len(held | snapshot_codes)
        rows.append(
            {
                "variant": run.variant,
                "snapshot_month": str(month),
                "aligned_strategy_date": strategy_date,
                "strategy_holding_count": len(held),
                "benchmark_snapshot_count": len(snapshot_codes),
                "intersection_count": intersection,
                "overlap_pct_of_strategy_holdings": intersection / len(held) * 100 if held else 0.0,
                "jaccard_pct": intersection / union * 100 if union else 0.0,
            }
        )
    return pd.DataFrame(rows)
