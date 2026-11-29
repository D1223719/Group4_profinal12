import unittest
from types import SimpleNamespace

import pandas as pd

from app.benchmark import build_formal_comparison


class FormalBenchmarkTests(unittest.TestCase):
    def setUp(self) -> None:
        dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
        self.run = SimpleNamespace(
            variant="V1",
            daily_values=pd.DataFrame(
                {
                    "date": dates,
                    "portfolio_value_ntd": [990.0, 1000.0, 1010.0],
                    "daily_return_pct": [-1.0, 1.010101, 1.0],
                }
            ),
        )
        self.benchmark = pd.DataFrame(
            {
                "date": dates,
                "reported_return_pct": [0.2, 0.5, -0.1],
            }
        )

    def test_unconfirmed_comparison_values_are_not_fabricated(self) -> None:
        result = build_formal_comparison(
            [self.run],
            self.benchmark,
            definitions_confirmed=False,
            initial_capital=1000,
        )
        row = result.iloc[0]
        self.assertEqual(row["0056_total_return_pct"], "待確認")
        self.assertEqual(row["strategy_minus_0056_return_pct"], "待確認")
        self.assertEqual(row["daily_tracking_error_pct"], "待確認")
        self.assertEqual(row["annualized_tracking_error_pct"], "待確認")

    def test_confirmed_comparison_requires_aligned_returns_and_calculates(self) -> None:
        result = build_formal_comparison(
            [self.run],
            self.benchmark,
            definitions_confirmed=True,
            initial_capital=1000,
        )
        self.assertAlmostEqual(result.iloc[0]["strategy_formal_total_return_pct"], 1.0)
        self.assertEqual(result.iloc[0]["status"], "依已確認報酬口徑計算")
        self.assertAlmostEqual(
            result.iloc[0]["annualized_tracking_error_pct"],
            result.iloc[0]["daily_tracking_error_pct"] * (252**0.5),
        )

    def test_confirmed_comparison_rejects_missing_benchmark_dates(self) -> None:
        with self.assertRaises(ValueError):
            build_formal_comparison(
                [self.run],
                self.benchmark.iloc[:2],
                definitions_confirmed=True,
                initial_capital=1000,
            )


if __name__ == "__main__":
    unittest.main()
