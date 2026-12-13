import unittest

import pandas as pd

from app.signal_dividend_yield import (
    calculate_dividend_yield,
    calculate_risk_adjusted_momentum_weights,
)
from app.universe_builder import build_universe


def make_universe() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "stock_code": code,
                "stock_name": code,
                "date": pd.Timestamp("2024-06-03"),
                "unadjusted_close_ntd": 100.0,
                "market_cap_ntd": cap,
                "volume_shares": 1000,
                "market_segment": "TSE",
            }
            for code, cap in [("1101", 500), ("1102", 400), ("1103", 300)]
        ]
    )


def make_dividend(
    code: str,
    amount: float | None,
    available: str | None,
    status: str = "candidate_valid_pending_TEJ_confirmation",
    amount_status: str | None = None,
) -> dict:
    if amount_status is None:
        amount_status = "missing" if amount is None else "positive"
    return {
        "stock_code": code,
        "source_fiscal_year": 2023,
        "cash_dividend_ntd_per_share": amount,
        "dividend_amount_status": amount_status,
        "ex_date": pd.Timestamp("2024-05-20"),
        "pit_available_date_candidate": pd.to_datetime(available),
        "announcement_date_status": status,
    }


class UniverseTests(unittest.TestCase):
    def test_universe_is_historical_and_uses_top_market_cap(self) -> None:
        rows = make_universe()
        rows.loc[len(rows)] = {
            "stock_code": "1104",
            "stock_name": "delisted-later",
            "date": pd.Timestamp("2024-06-03"),
            "unadjusted_close_ntd": 20,
            "market_cap_ntd": 600,
            "volume_shares": 100,
            "market_segment": "TSE",
        }
        rows.loc[len(rows)] = {
            "stock_code": "0056",
            "stock_name": "ETF",
            "date": pd.Timestamp("2024-06-03"),
            "unadjusted_close_ntd": 30,
            "market_cap_ntd": 900,
            "volume_shares": 100,
            "market_segment": "TSE",
        }
        rows.loc[len(rows)] = {
            "stock_code": "1201",
            "stock_name": "suspended",
            "date": pd.Timestamp("2024-06-03"),
            "unadjusted_close_ntd": 10,
            "market_cap_ntd": 800,
            "volume_shares": 0,
            "market_segment": "TSE",
        }
        universe = build_universe(rows, limit=2)
        self.assertEqual(universe["stock_code"].tolist(), ["1104", "1101"])

    def test_cap_limit_is_applied_after_historical_eligibility(self) -> None:
        rows = make_universe()
        expanded = pd.concat(
            [
                rows,
                pd.DataFrame(
                    [
                        {
                            "stock_code": f"{code:04d}",
                            "stock_name": str(code),
                            "date": pd.Timestamp("2024-06-03"),
                            "unadjusted_close_ntd": 10.0,
                            "market_cap_ntd": float(code),
                            "volume_shares": 1000,
                            "market_segment": "TSE",
                        }
                        for code in range(1200, 1360)
                    ]
                ),
            ],
            ignore_index=True,
        )
        universe = build_universe(expanded, limit=150)
        self.assertEqual(len(universe), 150)
        self.assertEqual(universe.iloc[0]["stock_code"], "1359")


class DividendYieldTests(unittest.TestCase):
    def test_few_positive_momentum_stocks_still_fully_weight_and_respect_cap(self) -> None:
        selected = pd.DataFrame(
            [
                {"stock_code": f"{i:04d}", "selected": True}
                for i in range(1101, 1151)
            ]
        )
        dates = pd.date_range("2023-06-05", "2024-06-03", periods=100)
        rows = []
        for i, code in enumerate(selected["stock_code"]):
            trend = 1.5 if i < 8 else 0.95
            for j, date in enumerate(dates):
                rows.append(
                    {
                        "stock_code": code,
                        "date": date,
                        "adjusted_close_ntd": trend ** (j / 30),
                    }
                )
        weighted = calculate_risk_adjusted_momentum_weights(
            selected,
            pd.DataFrame(rows),
            pd.Timestamp("2024-06-03"),
            max_weight=0.08,
        )
        self.assertAlmostEqual(float(weighted["target_weight"].sum()), 1.0)
        self.assertLessEqual(float(weighted["target_weight"].max()), 0.08)

    def test_risk_adjusted_momentum_weights_higher_score_more_weight_but_capped(self) -> None:
        selected = pd.DataFrame(
            [
                {"stock_code": "1101", "selected": True},
                {"stock_code": "1102", "selected": True},
                {"stock_code": "1103", "selected": True},
            ]
        )
        dates = pd.date_range("2023-06-05", "2024-06-03", periods=100)
        rows = []
        for code, trend in [("1101", 1.5), ("1102", 1.1), ("1103", 0.9)]:
            for i, date in enumerate(dates):
                rows.append(
                    {
                        "stock_code": code,
                        "date": date,
                        "adjusted_close_ntd": trend ** (i / 30),
                    }
                )
        weighted = calculate_risk_adjusted_momentum_weights(
            selected,
            pd.DataFrame(rows),
            pd.Timestamp("2024-06-03"),
            max_weight=0.50,
        )
        self.assertAlmostEqual(float(weighted["target_weight"].sum()), 1.0)
        self.assertLessEqual(float(weighted["target_weight"].max()), 0.50)
        self.assertGreater(
            float(weighted.loc[weighted["stock_code"].eq("1101"), "target_weight"].iloc[0]),
            float(weighted.loc[weighted["stock_code"].eq("1103"), "target_weight"].iloc[0]),
        )

    def test_highest_yield_is_ranked_first(self) -> None:
        universe = make_universe()
        dividends = pd.DataFrame(
            [
                make_dividend("1101", 1.0, "2024-06-01"),
                make_dividend("1102", 5.0, "2024-06-01"),
                make_dividend("1103", 3.0, "2024-06-01"),
            ]
        )
        result = calculate_dividend_yield(
            universe, dividends, pd.Timestamp("2024-06-03"), holdings_count=1
        )
        self.assertEqual(result.loc[result["selected"], "stock_code"].tolist(), ["1102"])

    def test_pit_is_strictly_before_signal_and_weights_are_yield_weighted(self) -> None:
        universe = make_universe()
        dividends = pd.DataFrame(
            [
                make_dividend("1101", 4.0, "2024-06-02"),
                make_dividend("1102", 2.0, "2024-06-02"),
                make_dividend("1103", 9.0, "2024-06-03"),
            ]
        )
        result = calculate_dividend_yield(
            universe, dividends, pd.Timestamp("2024-06-03"), holdings_count=2
        )
        selected = result.loc[result["selected"]]
        self.assertEqual(set(selected["stock_code"]), {"1101", "1102"})
        self.assertAlmostEqual(float(selected["target_weight"].sum()), 1.0)
        self.assertAlmostEqual(
            float(selected.loc[selected["stock_code"].eq("1101"), "target_weight"].iloc[0]),
            2 / 3,
        )
        next_day = calculate_dividend_yield(
            universe, dividends, pd.Timestamp("2024-06-04"), holdings_count=1
        )
        self.assertEqual(next_day.loc[next_day["selected"], "stock_code"].tolist(), ["1103"])

    def test_missing_and_invalid_dividend_records_are_not_zero_filled(self) -> None:
        universe = make_universe()
        dividends = pd.DataFrame(
            [
                make_dividend("1101", None, "2024-05-21"),
                make_dividend(
                    "1102",
                    5.0,
                    None,
                    status="missing_announcement_date",
                ),
                make_dividend(
                    "1103",
                    6.0,
                    None,
                    status="announcement_after_ex_date",
                ),
            ]
        )
        result = calculate_dividend_yield(
            universe, dividends, pd.Timestamp("2024-06-03"), holdings_count=3
        )
        self.assertFalse(result["selected"].any())
        self.assertTrue(result["dividend_data_status"].eq("incomplete_pit_or_amount").all())
        self.assertTrue(result["trailing_dividend_yield"].isna().all())

    def test_deliberately_leaky_selector_is_rejected_by_pit_assertion(self) -> None:
        universe = make_universe()
        dividends = pd.DataFrame([make_dividend("1101", 5.0, "2024-06-05")])
        correct = calculate_dividend_yield(
            universe, dividends, pd.Timestamp("2024-06-03"), holdings_count=1
        )
        self.assertFalse(correct["selected"].any())

        # Negative control: simulate a selector bug by backdating the availability date.
        broken_dividends = dividends.copy()
        broken_dividends["pit_available_date_candidate"] = pd.Timestamp("2024-06-01")
        broken = calculate_dividend_yield(
            universe, broken_dividends, pd.Timestamp("2024-06-03"), holdings_count=1
        )
        with self.assertRaises(AssertionError):
            assert not broken["selected"].any()


if __name__ == "__main__":
    unittest.main()
