from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass
class BacktestData:
    prices: pd.DataFrame
    dividends: pd.DataFrame
    benchmark: pd.DataFrame
    holdings: pd.DataFrame
    invalid_numeric_values: dict[str, int]


PRICE_COLUMNS = [
    "stock_code",
    "stock_name",
    "date",
    "adjusted_close_ntd",
    "unadjusted_close_ntd",
    "market_cap_ntd",
    "volume_shares",
    "market_segment",
]
PRICE_SOURCE_COLUMN_INDICES = [0, 1, 2, 3, 4, 5, 6, 11]
DIVIDEND_COLUMNS = [
    "stock_code",
    "stock_name",
    "source_fiscal_year",
    "payout_slot",
    "cash_dividend_ntd_per_share",
    "dividend_amount_status",
    "ex_date",
    "announcement_date",
    "announcement_date_status",
    "pit_available_date_candidate",
    "pit_status",
]


def load_inputs(processed_dir: Path) -> BacktestData:
    """Load only the processed fields used by the signal and portfolio engine."""
    prices = pd.read_csv(
        processed_dir / "prices.csv",
        encoding="utf-8-sig",
        usecols=PRICE_SOURCE_COLUMN_INDICES,
        dtype="string",
        low_memory=False,
    )
    prices.columns = PRICE_COLUMNS
    dividends = pd.read_csv(
        processed_dir / "dividends.csv",
        encoding="utf-8-sig",
        usecols=DIVIDEND_COLUMNS,
        dtype={"stock_code": "string", "stock_name": "string", "payout_slot": "string"},
        low_memory=False,
    )
    benchmark = pd.read_csv(
        processed_dir / "benchmark.csv",
        encoding="utf-8-sig",
        usecols=[
            "date",
            "close_ntd",
            "reported_return_pct",
            "close_to_close_price_return_pct",
            "distribution_amount_ntd_per_share",
        ],
        low_memory=False,
    )
    holdings = pd.read_csv(
        processed_dir / "holdings.csv",
        encoding="utf-8-sig",
        usecols=["snapshot_month", "stock_code", "stock_name"],
        dtype={"snapshot_month": "string", "stock_code": "string", "stock_name": "string"},
        low_memory=False,
    )

    prices["date"] = pd.to_datetime(prices["date"], errors="coerce")
    dividends["ex_date"] = pd.to_datetime(dividends["ex_date"], errors="coerce")
    dividends["announcement_date"] = pd.to_datetime(
        dividends["announcement_date"], errors="coerce"
    )
    dividends["pit_available_date_candidate"] = pd.to_datetime(
        dividends["pit_available_date_candidate"], errors="coerce"
    )
    benchmark["date"] = pd.to_datetime(benchmark["date"], errors="coerce")
    dividends["source_fiscal_year"] = pd.to_numeric(
        dividends["source_fiscal_year"], errors="coerce"
    ).astype("Int64")

    invalid_numeric_values: dict[str, int] = {}
    numeric_columns = {
        "adjusted_close_ntd": prices["adjusted_close_ntd"],
        "unadjusted_close_ntd": prices["unadjusted_close_ntd"],
        "market_cap_ntd": prices["market_cap_ntd"],
        "volume_shares": prices["volume_shares"],
        "cash_dividend_ntd_per_share": dividends["cash_dividend_ntd_per_share"],
        "benchmark_close_ntd": benchmark["close_ntd"],
    }
    for column, values in numeric_columns.items():
        converted = pd.to_numeric(values, errors="coerce")
        invalid_numeric_values[column] = int((values.notna() & converted.isna()).sum())
        if column.startswith("benchmark_"):
            benchmark["close_ntd"] = converted
        elif column == "cash_dividend_ntd_per_share":
            dividends["cash_dividend_ntd_per_share"] = converted
        else:
            prices[column] = converted

    if prices["date"].isna().any() or prices["stock_code"].isna().any():
        raise ValueError("prices.csv contains rows without a valid date or stock code")
    if prices.duplicated(["stock_code", "date"]).any():
        raise ValueError("prices.csv contains duplicate stock_code/date keys")
    if dividends["stock_code"].isna().any():
        raise ValueError("dividends.csv contains rows without a stock code")

    prices["stock_code"] = prices["stock_code"].str.strip()
    dividends["stock_code"] = dividends["stock_code"].str.strip()
    holdings["stock_code"] = holdings["stock_code"].str.strip()
    prices = prices.sort_values(["date", "stock_code"], kind="stable").reset_index(drop=True)
    dividends = dividends.sort_values(
        ["stock_code", "pit_available_date_candidate", "source_fiscal_year", "payout_slot"],
        kind="stable",
        na_position="last",
    ).reset_index(drop=True)
    benchmark = benchmark.sort_values("date", kind="stable").reset_index(drop=True)
    holdings = holdings.sort_values(["snapshot_month", "stock_code"], kind="stable").reset_index(
        drop=True
    )

    return BacktestData(
        prices=prices,
        dividends=dividends,
        benchmark=benchmark,
        holdings=holdings,
        invalid_numeric_values=invalid_numeric_values,
    )
