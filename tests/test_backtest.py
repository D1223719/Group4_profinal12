import unittest

import pandas as pd

from app.backtest import equity_curve, run_strategy


def synthetic_inputs(zero_volume_on_entry: bool = False, suspended_day: bool = False):
    dates = pd.to_datetime(
        [
            "2017-12-28",
            "2017-12-29",
            "2018-01-02",
            "2018-01-03",
            "2018-06-28",
            "2018-06-29",
            "2018-07-02",
            "2018-07-03",
        ]
    )
    rows = []
    closes = {
        "1101": [10, 10, 10, 11, 11, 11, 12, 12],
        "1102": [20, 20, 20, 20, 21, 21, 21, 22],
    }
    for code, values in closes.items():
        for i, date in enumerate(dates):
            if suspended_day and code == "1101" and date == pd.Timestamp("2018-01-03"):
                continue
            volume = 0 if zero_volume_on_entry and code == "1101" and date == pd.Timestamp("2018-01-02") else 1000
            rows.append(
                {
                    "stock_code": code,
                    "stock_name": code,
                    "date": date,
                    "adjusted_close_ntd": float(values[i]),
                    "unadjusted_close_ntd": float(values[i]),
                    "market_cap_ntd": 2_000_000 if code == "1101" else 1_000_000,
                    "volume_shares": volume,
                    "market_segment": "TSE",
                }
            )
    prices = pd.DataFrame(rows)
    dividends = pd.DataFrame(
        [
            {
                "stock_code": code,
                "source_fiscal_year": 2017,
                "payout_slot": "Q4",
                "cash_dividend_ntd_per_share": amount,
                "dividend_amount_status": "positive",
                "ex_date": pd.Timestamp("2017-01-03"),
                "announcement_date": pd.Timestamp("2017-01-02"),
                "announcement_date_status": "candidate_valid_pending_TEJ_confirmation",
                "pit_available_date_candidate": pd.Timestamp("2017-01-03"),
                "pit_status": "next_trading_day_candidate_pending_TEJ_confirmation",
            }
            for code, amount in [("1101", 4.0), ("1102", 2.0)]
        ]
    )
    config = {
        "start_date": "2018-01-01",
        "end_date": "2018-07-03",
        "market_cap_universe_size": 150,
        "window_months": 12,
        "v1_holdings_count": 2,
        "v2_holdings_before_2022_12": 2,
        "v2_holdings_from_2022_12": 2,
        "initial_capital_ntd": 1_000_000,
        "commission_rate": 0.001425,
        "sell_tax_rate": 0.003,
        "slippage_bps_per_side": 10,
        "annual_trading_days": 252,
        "risk_free_rate_annual": 0.0,
    }
    return prices, dividends, dates, config


class BacktestTests(unittest.TestCase):
    def test_single_variant_uses_fixed_holdings_count(self) -> None:
        prices, dividends, calendar, config = synthetic_inputs()
        config["single_holdings_count"] = 2
        config["momentum_window_months"] = 12
        config["single_max_weight"] = 0.08
        run = run_strategy(prices, dividends, pd.DatetimeIndex(calendar), config, "SINGLE", set())
        self.assertEqual(run.variant, "SINGLE")
        self.assertEqual(run.rebalance_events.iloc[0]["selected_count"], 2)
        weights = list(run.weights_by_day[pd.Timestamp("2018-01-02")].values())
        self.assertAlmostEqual(sum(weights), 1.0)

    def test_signal_date_precedes_execution_and_cost_is_charged(self) -> None:
        prices, dividends, calendar, config = synthetic_inputs()
        run = run_strategy(prices, dividends, pd.DatetimeIndex(calendar), config, "V1", set())
        first = run.rebalance_events.iloc[0]
        self.assertEqual(first["signal_date"], pd.Timestamp("2017-12-29"))
        self.assertEqual(first["execution_date"], pd.Timestamp("2018-01-02"))
        self.assertGreater(first["transaction_cost_ntd"], 0)
        self.assertLess(first["nav_after_trade_ntd"], config["initial_capital_ntd"])
        self.assertAlmostEqual(
            first["nav_before_trade_ntd"] - first["nav_after_trade_ntd"],
            first["transaction_cost_ntd"],
        )
        self.assertAlmostEqual(
            first["transaction_cost_ntd"],
            first["commission_cost_ntd"]
            + first["sell_tax_cost_ntd"]
            + first["slippage_cost_ntd"],
        )
        self.assertAlmostEqual(first["gross_turnover_pct"], 100.0)
        self.assertAlmostEqual(first["one_way_turnover_pct"], 50.0)
        curve = equity_curve(run.daily_values, config["initial_capital_ntd"])
        self.assertAlmostEqual(
            curve.iloc[0]["drawdown_pct"],
            (first["nav_after_trade_ntd"] / config["initial_capital_ntd"] - 1) * 100,
        )

    def test_july_2018_sensitivity_does_not_use_2017_december_entry(self) -> None:
        prices, dividends, calendar, config = synthetic_inputs()
        july_config = dict(config, start_date="2018-07-01")
        run = run_strategy(
            prices,
            dividends,
            pd.DatetimeIndex(calendar),
            july_config,
            "V1_Jul2018",
            set(),
        )
        self.assertEqual(run.rebalance_events.iloc[0]["signal_date"], pd.Timestamp("2018-06-29"))
        self.assertEqual(run.daily_values["date"].min(), pd.Timestamp("2018-07-02"))

    def test_weights_drift_with_returns_without_daily_reweighting(self) -> None:
        prices, dividends, calendar, config = synthetic_inputs()
        run = run_strategy(prices, dividends, pd.DatetimeIndex(calendar), config, "V1", set())
        before = run.weights_by_day[pd.Timestamp("2018-01-02")]["1101"]
        after = run.weights_by_day[pd.Timestamp("2018-01-03")]["1101"]
        self.assertGreater(after, before)

    def test_zero_volume_target_is_not_filled(self) -> None:
        prices, dividends, calendar, config = synthetic_inputs(zero_volume_on_entry=True)
        run = run_strategy(prices, dividends, pd.DatetimeIndex(calendar), config, "V1", set())
        first = run.rebalance_events.iloc[0]
        self.assertEqual(first["unfilled_target_count"], 1)
        self.assertNotIn("1101", run.weights_by_day[pd.Timestamp("2018-01-02")])

    def test_suspension_is_stale_marked_and_return_is_unknown(self) -> None:
        prices, dividends, calendar, config = synthetic_inputs(suspended_day=True)
        run = run_strategy(prices, dividends, pd.DatetimeIndex(calendar), config, "V1", set())
        day = run.daily_values.loc[run.daily_values["date"].eq(pd.Timestamp("2018-01-03"))].iloc[0]
        self.assertEqual(day["stale_holding_count"], 1)
        self.assertTrue(pd.isna(day["daily_return_pct"]))


if __name__ == "__main__":
    unittest.main()
