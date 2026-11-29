from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.backtest import (
    annual_returns,
    compare_holdings_overlap,
    equity_curve,
    load_config,
    performance_metrics,
    run_strategy,
    turnover_summary,
)
from app.benchmark import build_formal_comparison
from app.data_loader import load_inputs
from app.report import (
    build_diagnostics,
    parse_disputed_keys,
    write_equity_plot,
    write_report,
)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    processed_dir = root / "processed"
    results_dir = root / "results"
    config = load_config(root / "features" / "backtest_config.json")
    data = load_inputs(processed_dir)
    trading_calendar = pd.DatetimeIndex(
        data.prices.loc[data.prices["market_segment"].eq("TSE"), "date"].unique()
    ).sort_values()
    disputed_keys = parse_disputed_keys(
        processed_dir / "DATA_PREPROCESSING_REPORT.md"
    )

    runs = []
    for variant in ("V1", "V2"):
        runs.append(
            run_strategy(
                data.prices,
                data.dividends,
                trading_calendar,
                config,
                variant,
                disputed_keys,
            )
        )
    july_config = dict(config, start_date=config["sensitivity_start_date"])
    for variant in ("V1_Jul2018", "V2_Jul2018"):
        runs.append(
            run_strategy(
                data.prices,
                data.dividends,
                trading_calendar,
                july_config,
                variant,
                disputed_keys,
            )
        )

    daily_values = pd.concat([run.daily_values for run in runs], ignore_index=True)
    rebalance_events = pd.concat(
        [run.rebalance_events for run in runs], ignore_index=True
    )
    rebalance_holdings = pd.concat(
        [run.rebalance_holdings for run in runs], ignore_index=True
    )
    annual = pd.concat(
        [
            annual_returns(run.daily_values, float(config["initial_capital_ntd"]))
            for run in runs
        ],
        ignore_index=True,
    )
    overlap = pd.concat(
        [
            compare_holdings_overlap(run, data.holdings, trading_calendar)
            for run in runs
        ],
        ignore_index=True,
    )
    curves = pd.concat(
        [
            equity_curve(run.daily_values, float(config["initial_capital_ntd"]))
            for run in runs
        ],
        ignore_index=True,
    )
    formal_comparison = build_formal_comparison(
        runs,
        data.benchmark,
        definitions_confirmed=bool(config["benchmark_return_definition_confirmed"])
        and bool(config["adjusted_price_distribution_treatment_confirmed"]),
        initial_capital=float(config["initial_capital_ntd"]),
        annual_trading_days=int(config["annual_trading_days"]),
    )
    diagnostics = build_diagnostics(root, data, disputed_keys, runs)
    results_dir.mkdir(parents=True, exist_ok=True)

    daily_values.to_csv(
        results_dir / "daily_values.csv", index=False, encoding="utf-8-sig"
    )
    rebalance_events.to_csv(
        results_dir / "rebalance_events.csv", index=False, encoding="utf-8-sig"
    )
    rebalance_holdings.to_csv(
        results_dir / "rebalance_holdings.csv", index=False, encoding="utf-8-sig"
    )
    annual.to_csv(results_dir / "annual_returns.csv", index=False, encoding="utf-8-sig")
    overlap.to_csv(
        results_dir / "holdings_overlap.csv", index=False, encoding="utf-8-sig"
    )
    pd.concat(
        [run.signal_diagnostics for run in runs], ignore_index=True
    ).to_csv(results_dir / "signal_diagnostics.csv", index=False, encoding="utf-8-sig")
    curves.to_csv(results_dir / "equity_curves.csv", index=False, encoding="utf-8-sig")
    turnover_summary(rebalance_events).to_csv(
        results_dir / "turnover_summary.csv", index=False, encoding="utf-8-sig"
    )
    formal_comparison.to_csv(
        results_dir / "formal_benchmark_comparison.csv",
        index=False,
        encoding="utf-8-sig",
    )
    write_equity_plot(curves, results_dir / "equity_and_drawdown.png")
    write_report(
        results_dir / "BACKTEST_REPORT.md",
        config,
        diagnostics,
        runs,
        overlap,
        formal_comparison,
    )

    for run in runs:
        metrics = performance_metrics(run.daily_values, config)
        print(
            f"{run.variant}: days={len(run.daily_values):,}, "
            f"total_return={metrics['total_return_pct']:.2f}%, "
            f"CAGR={metrics['cagr_pct']:.2f}%, "
            f"stale_days={metrics['stale_mark_days']:,}"
        )
    print(f"Report: {results_dir / 'BACKTEST_REPORT.md'}")


if __name__ == "__main__":
    main()
