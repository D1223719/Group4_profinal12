from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app.backtest import (
    StrategyRun,
    annual_returns,
    equity_curve,
    performance_metrics,
    turnover_summary,
)
from app.data_loader import BacktestData


def parse_disputed_keys(preprocessing_report: Path) -> set[tuple[str, int]]:
    text = preprocessing_report.read_text(encoding="utf-8")
    marker = "| 年度 | 股票代號 | 名稱 | 年度累計"
    start = text.find(marker)
    if start < 0:
        raise ValueError(f"Could not find annual dividend mismatch table in {preprocessing_report}")
    table_lines = text[start:].splitlines()[1:]
    keys: set[tuple[str, int]] = set()
    for line in table_lines:
        if not line.startswith("|"):
            break
        match = re.match(r"\|\s*(\d{4})\s*\|\s*([A-Za-z0-9]+)\s*\|", line)
        if match:
            keys.add((match.group(2), int(match.group(1))))
    return keys


def _format_num(value: Any, digits: int = 2) -> str:
    if value is None or pd.isna(value):
        return "—"
    if isinstance(value, (int, np.integer)):
        return f"{value:,}"
    if isinstance(value, (float, np.floating)):
        return f"{value:,.{digits}f}"
    return str(value)


def _markdown_table(frame: pd.DataFrame, columns: list[str], digits: int = 2) -> str:
    if frame.empty:
        return "（無資料）"
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    rows = []
    for row in frame.itertuples(index=False, name=None):
        rows.append("| " + " | ".join(_format_num(value, digits) for value in row) + " |")
    return "\n".join([header, separator, *rows])


def inspect_pit_counts(dividends: pd.DataFrame) -> pd.DataFrame:
    positive = dividends["dividend_amount_status"].eq("positive")
    positive_rows = dividends.loc[positive]
    denominator = len(positive_rows)
    valid = (
        positive_rows["announcement_date_status"].eq(
            "candidate_valid_pending_TEJ_confirmation"
        )
        & positive_rows["pit_available_date_candidate"].notna()
    )
    missing = positive_rows["announcement_date_status"].eq("missing_announcement_date")
    invalid = ~(valid | missing)
    counts = [
        ("有效 PIT 候選日期", int(valid.sum())),
        ("缺公告日期", int(missing.sum())),
        ("無效公告日期／無可用候選日", int(invalid.sum())),
    ]
    return pd.DataFrame(
        [
            {
                "類別": label,
                "筆數": count,
                "正股利事件占比": count / denominator * 100 if denominator else math.nan,
            }
            for label, count in counts
        ]
    )


def _market_cap_check(root: Path) -> dict[str, Any]:
    candidates = []
    for source in (root / "CSV_Output").rglob("2017DataExport.csv"):
        columns = pd.read_csv(source, encoding="utf-8-sig", nrows=0).columns
        if len(columns) == 36:
            candidates.append(source)
    if len(candidates) != 1:
        raise ValueError(
            "Expected exactly one 2017 unadjusted 36-column export for market-cap validation; "
            f"found {len(candidates)}"
        )
    source = candidates[0]
    sample_source = pd.read_csv(
        source,
        encoding="utf-8-sig",
        usecols=[0, 2, 6, 11, 12],
        dtype="string",
        low_memory=False,
    )
    sample_source.columns = [
        "stock_code",
        "date",
        "close_ntd",
        "shares_thousand",
        "market_cap_million",
    ]
    for column in ("close_ntd", "shares_thousand", "market_cap_million"):
        sample_source[column] = pd.to_numeric(sample_source[column], errors="coerce")
    valid = sample_source.dropna(
        subset=["close_ntd", "shares_thousand", "market_cap_million"]
    )
    valid = valid.loc[(valid["close_ntd"] > 0) & (valid["shares_thousand"] > 0)].copy()
    valid["calculated_market_cap_million"] = (
        valid["close_ntd"] * valid["shares_thousand"] / 1000
    )
    valid["absolute_relative_error_pct"] = (
        valid["market_cap_million"] / valid["calculated_market_cap_million"] - 1
    ).abs() * 100
    step = max(1, math.ceil(len(valid) / 1000))
    sample = valid.iloc[::step]
    return {
        "source": str(source.relative_to(root)),
        "valid_rows": len(valid),
        "sample_rows": len(sample),
        "median_abs_relative_error_pct": float(
            sample["absolute_relative_error_pct"].median()
        ),
        "p90_abs_relative_error_pct": float(
            sample["absolute_relative_error_pct"].quantile(0.90)
        ),
        "p99_abs_relative_error_pct": float(
            sample["absolute_relative_error_pct"].quantile(0.99)
        ),
        "max_abs_relative_error_pct": float(
            sample["absolute_relative_error_pct"].max()
        ),
    }


def _status_flag_counts(processed_dir: Path) -> dict[str, dict[str, int]]:
    path = processed_dir / "prices.csv"
    names = ["注意股票(A)", "處置股票(D)", "全額交割(Y)"]
    counts = {name: {} for name in names}
    for chunk in pd.read_csv(
        path,
        encoding="utf-8-sig",
        usecols=[8, 9, 10],
        dtype="string",
        low_memory=False,
        chunksize=250_000,
    ):
        for column, name in zip(chunk.columns, names):
            values = chunk[column].dropna().astype(str)
            for value, count in values.value_counts().items():
                counts[name][value] = counts[name].get(value, 0) + int(count)
    return counts


def _historical_coverage(prices: pd.DataFrame) -> dict[str, Any]:
    common = prices.loc[
        prices["market_segment"].eq("TSE")
        & prices["stock_code"].astype("string").str.match(r"^[1-8]\d{3}$")
    ]
    date_end = prices["date"].max()
    spans = common.groupby("stock_code", observed=True)["date"].agg(["min", "max", "size"])
    terminal = spans.loc[spans["max"] < date_end]
    long_terminal = spans.loc[spans["max"] < (date_end - pd.Timedelta(days=365))]
    zero_volume = common.loc[common["volume_shares"].eq(0)]
    return {
        "common_code_count": int(spans.shape[0]),
        "price_date_end": date_end,
        "terminal_code_count": int(len(terminal)),
        "terminal_over_365d_count": int(len(long_terminal)),
        "terminal_examples": [
            f"{code} ({date:%Y-%m-%d})"
            for code, date in terminal["max"].sort_values().head(8).items()
        ],
        "zero_volume_rows": int(len(zero_volume)),
        "zero_volume_by_year": {
            int(year): int(count)
            for year, count in zero_volume.groupby(zero_volume["date"].dt.year).size().items()
        },
        "market_segments": {
            str(key): int(value)
            for key, value in prices["market_segment"].value_counts(dropna=False).items()
        },
    }


def _benchmark_diagnostic(benchmark: pd.DataFrame) -> dict[str, int | float]:
    ordered = benchmark.sort_values("date").copy()
    valid = ordered["reported_return_pct"].notna() & ordered[
        "close_to_close_price_return_pct"
    ].notna()
    matches = (
        ordered.loc[valid, "reported_return_pct"]
        .sub(ordered.loc[valid, "close_to_close_price_return_pct"])
        .abs()
        .le(0.01)
    )
    cash_rows = ordered["distribution_amount_ntd_per_share"].notna()
    previous_close = ordered["close_ntd"].shift()
    cash_adjusted = (
        (ordered["close_ntd"] + ordered["distribution_amount_ntd_per_share"])
        / previous_close
        - 1
    ) * 100
    cash_valid = cash_rows & ordered["reported_return_pct"].notna() & previous_close.gt(0)
    cash_matches = (
        ordered.loc[cash_valid, "reported_return_pct"]
        .sub(cash_adjusted.loc[cash_valid])
        .abs()
        .le(0.01)
    )
    return {
        "price_return_comparable": int(valid.sum()),
        "price_return_matches": int(matches.sum()),
        "cash_distribution_rows": int(cash_valid.sum()),
        "cash_adjusted_matches": int(cash_matches.sum()),
    }


def _adjusted_stock_dividend_diagnostic(
    prices: pd.DataFrame, dividends: pd.DataFrame
) -> dict[str, int | float]:
    events = dividends.loc[
        dividends["dividend_amount_status"].eq("positive")
        & dividends["ex_date"].notna()
        & dividends["cash_dividend_ntd_per_share"].gt(0),
        ["stock_code", "ex_date", "cash_dividend_ntd_per_share"],
    ].groupby(["stock_code", "ex_date"], as_index=False).agg(
        cash_dividend_ntd_per_share=("cash_dividend_ntd_per_share", "sum")
    )
    calendar = pd.DatetimeIndex(prices["date"].unique()).sort_values()
    indices = calendar.get_indexer(events["ex_date"])
    valid_indices = indices > 0
    events = events.loc[valid_indices].copy()
    indices = indices[valid_indices]
    if events.empty:
        return {
            "event_count": 0,
            "matched_event_count": 0,
            "adjusted_closer_to_cash_adjusted_count": 0,
            "median_adjusted_abs_error_pct": float("nan"),
            "median_unadjusted_abs_error_pct": float("nan"),
        }
    events["previous_date"] = calendar[indices - 1].to_numpy()
    event_codes = set(events["stock_code"].astype(str))
    price_columns = [
        "stock_code",
        "date",
        "adjusted_close_ntd",
        "unadjusted_close_ntd",
    ]
    relevant_prices = prices.loc[
        prices["stock_code"].astype(str).isin(event_codes), price_columns
    ]
    keys = pd.concat(
        [
            events[["stock_code", "ex_date"]].rename(columns={"ex_date": "date"}),
            events[["stock_code", "previous_date"]].rename(
                columns={"previous_date": "date"}
            ),
        ],
        ignore_index=True,
    ).drop_duplicates()
    quotes = keys.merge(
        relevant_prices, on=["stock_code", "date"], how="left", validate="one_to_one"
    )
    today = quotes.rename(
        columns={
            "date": "ex_date",
            "adjusted_close_ntd": "adjusted_close_on_ex_date",
            "unadjusted_close_ntd": "unadjusted_close_on_ex_date",
        }
    )
    prior = quotes.rename(
        columns={
            "date": "previous_date",
            "adjusted_close_ntd": "adjusted_close_previous",
            "unadjusted_close_ntd": "unadjusted_close_previous",
        }
    )
    matched = events.merge(
        today,
        on=["stock_code", "ex_date"],
        how="left",
        validate="one_to_one",
    ).merge(
        prior,
        on=["stock_code", "previous_date"],
        how="left",
        validate="one_to_one",
    )
    matched = matched.dropna(
        subset=[
            "adjusted_close_on_ex_date",
            "unadjusted_close_on_ex_date",
            "adjusted_close_previous",
            "unadjusted_close_previous",
        ]
    )
    matched = matched.loc[
        (matched["adjusted_close_on_ex_date"] > 0)
        & (matched["unadjusted_close_on_ex_date"] > 0)
        & (matched["adjusted_close_previous"] > 0)
        & (matched["unadjusted_close_previous"] > 0)
    ].copy()
    if matched.empty:
        return {
            "event_count": int(len(events)),
            "matched_event_count": 0,
            "adjusted_closer_to_cash_adjusted_count": 0,
            "median_adjusted_abs_error_pct": float("nan"),
            "median_unadjusted_abs_error_pct": float("nan"),
        }
    adjusted_return = (
        matched["adjusted_close_on_ex_date"] / matched["adjusted_close_previous"] - 1
    ) * 100
    raw_return = (
        matched["unadjusted_close_on_ex_date"]
        / matched["unadjusted_close_previous"]
        - 1
    ) * 100
    cash_adjusted_return = (
        (
            matched["unadjusted_close_on_ex_date"]
            + matched["cash_dividend_ntd_per_share"]
        )
        / matched["unadjusted_close_previous"]
        - 1
    ) * 100
    return {
        "event_count": int(len(events)),
        "matched_event_count": int(len(matched)),
        "adjusted_closer_to_cash_adjusted_count": int(
            adjusted_return.sub(cash_adjusted_return).abs().lt(
                raw_return.sub(cash_adjusted_return).abs()
            ).sum()
        ),
        "median_adjusted_abs_error_pct": float(
            adjusted_return.sub(cash_adjusted_return).abs().median()
        ),
        "median_unadjusted_abs_error_pct": float(
            raw_return.sub(cash_adjusted_return).abs().median()
        ),
    }


def build_diagnostics(
    root: Path,
    data: BacktestData,
    disputed_keys: set[tuple[str, int]],
    runs: list[StrategyRun],
) -> dict[str, Any]:
    pit_counts = inspect_pit_counts(data.dividends)
    positive_valid_pit = data.dividends.loc[
        data.dividends["dividend_amount_status"].eq("positive")
        & data.dividends["announcement_date_status"].eq(
            "candidate_valid_pending_TEJ_confirmation"
        ),
        "pit_available_date_candidate",
    ]
    return {
        "pit_counts": pit_counts,
        "positive_dividend_count": int(data.dividends["dividend_amount_status"].eq("positive").sum()),
        "earliest_valid_pit_date": positive_valid_pit.min(),
        "disputed_keys": sorted(disputed_keys, key=lambda item: (item[1], item[0])),
        "market_cap": _market_cap_check(root),
        "historical_coverage": _historical_coverage(data.prices),
        "status_flags": _status_flag_counts(root / "processed"),
        "benchmark": _benchmark_diagnostic(data.benchmark),
        "adjusted_stock_dividend": _adjusted_stock_dividend_diagnostic(
            data.prices, data.dividends
        ),
        "invalid_numeric_values": data.invalid_numeric_values,
        "runs": runs,
    }


def write_equity_plot(curves: pd.DataFrame, output_path: Path) -> None:
    figure, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for variant, group in curves.groupby("variant", sort=True):
        axes[0].plot(
            group["date"],
            group["cumulative_return_pct"],
            label=variant,
            linewidth=1.2,
        )
        axes[1].plot(
            group["date"],
            group["drawdown_pct"],
            label=variant,
            linewidth=1.0,
        )
    axes[0].set_title("Exploratory cumulative return")
    axes[0].set_ylabel("Return (%)")
    axes[1].set_title("Drawdown (underwater curve)")
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].set_xlabel("Date")
    for axis in axes:
        axis.grid(True, alpha=0.25)
        axis.legend(loc="best")
    figure.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160)
    plt.close(figure)


def write_report(
    output_path: Path,
    config: dict[str, Any],
    diagnostics: dict[str, Any],
    runs: list[StrategyRun],
    overlap: pd.DataFrame,
    formal_comparison: pd.DataFrame,
) -> None:
    metrics_rows = []
    annual_frames = []
    for run in runs:
        metrics = performance_metrics(run.daily_values, config)
        metrics_rows.append(
            {
                "版本": run.variant,
                "累積報酬％": metrics["total_return_pct"],
                "年化報酬％": metrics["cagr_pct"],
                "年化波動％": metrics["annualized_volatility_pct"],
                "最大回撤％": metrics["max_drawdown_pct"],
                "Sharpe": metrics["sharpe_ratio"],
                "期末資產": metrics["final_value_ntd"],
                "有效日報酬數": metrics["valid_daily_return_count"],
                "停牌／缺列估值日": metrics["stale_mark_days"],
            }
        )
        annual_frames.append(
            annual_returns(run.daily_values, float(config["initial_capital_ntd"]))
        )
    metrics_table = pd.DataFrame(metrics_rows)
    all_events = pd.concat([run.rebalance_events for run in runs], ignore_index=True)
    all_events["signal_date"] = pd.to_datetime(all_events["signal_date"]).dt.strftime(
        "%Y-%m-%d"
    )
    all_events["execution_date"] = pd.to_datetime(
        all_events["execution_date"]
    ).dt.strftime("%Y-%m-%d")
    turnover = turnover_summary(all_events)
    turnover_report = turnover[
        [
            "variant",
            "rebalance_count",
            "mean_one_way_turnover_pct",
            "mean_gross_turnover_pct",
            "mean_buy_turnover_pct",
            "mean_sell_turnover_pct",
            "total_transaction_cost_ntd",
        ]
    ]
    annual = pd.concat(annual_frames, ignore_index=True) if annual_frames else pd.DataFrame()
    annual_table = annual.pivot(
        index="year", columns="variant", values="annual_return_pct"
    ).reset_index()
    annual_table["year"] = annual_table["year"].astype(str)
    annual_table.loc[annual_table["year"].eq("2026"), "year"] = "2026*"
    pit_table = diagnostics["pit_counts"]
    coverage = diagnostics["historical_coverage"]
    cap = diagnostics["market_cap"]
    benchmark = diagnostics["benchmark"]
    adjusted_stock = diagnostics["adjusted_stock_dividend"]
    run_diagnostics = pd.concat(
        [run.signal_diagnostics for run in runs], ignore_index=True
    )
    selected_count_summary = run_diagnostics.groupby("variant").agg(
        signals=("signal_date", "count"),
        requested=("requested_holdings", "sum"),
        selected=("selected_count", "sum"),
    )
    sensitivity_summary = run_diagnostics.groupby("variant").agg(
        signals_changed=("selected_set_changes_if_disputes_excluded", "sum"),
        selected_disputed_code_appearances=("disputed_codes_selected", "sum"),
        usable_disputed_events=("disputed_usable_event_count", "sum"),
    ).reset_index()
    overlap_summary = (
        overlap.groupby("variant")
        .agg(
            snapshots=("snapshot_month", "count"),
            mean_strategy_coverage=("overlap_pct_of_strategy_holdings", "mean"),
            mean_jaccard=("jaccard_pct", "mean"),
        )
        .reset_index()
        if not overlap.empty
        else pd.DataFrame()
    )
    status_text = "；".join(
        f"{name}：" + "、".join(
            f"{value}={count:,}" for value, count in sorted(values.items())
        )
        for name, values in diagnostics["status_flags"].items()
    )
    zero_volume_years = "、".join(
        f"{year}年 {count:,}列"
        for year, count in sorted(coverage["zero_volume_by_year"].items())
    )
    pit_lines = _markdown_table(
        pit_table[["類別", "筆數", "正股利事件占比"]],
        ["類別", "筆數", "占 8,721 筆正股利事件％"],
    )
    mismatch_lines = "\n".join(
        f"- {year} 年、股票 {code}" for code, year in diagnostics["disputed_keys"]
    ) or "- 無差異紀錄"
    overlap_for_report = overlap_summary.rename(
        columns={
            "mean_strategy_coverage": "策略持股平均交集％",
            "mean_jaccard": "Jaccard 平均％",
        }
    )
    overlap_table = _markdown_table(
        overlap_for_report,
        ["variant", "snapshots", "策略持股平均交集％", "Jaccard 平均％"],
    )
    report = f"""# 第四組 0056 ETF 簡化複製策略－探索性回測報告

- 實際執行日期：{pd.Timestamp.now().date()}
- 輸入：`processed/` 標準化資料；市值抽樣檢查另唯讀 `CSV_Output/`。
- 狀態：**探索性結果，尚未通過正式績效驗證**。TEJ 調整股價／報酬及 PIT 欄位定義尚未確認。
- 未修改原始 CSV，未上傳 TEJ 授權資料，未推送 GitHub。

## 1. 回測前補充檢查

### 正股利事件的 PIT 日期品質

分母只用正股利事件（共 {diagnostics['positive_dividend_count']:,} 筆），明確零股利未列入分母。候選日期只按前處理狀態分類；「有效候選」仍待 TEJ 欄位語意確認。

{pit_lines}

### 年度累計股利差異對候選池的影響

前處理報告列出 {len(diagnostics['disputed_keys'])} 筆股票年度差異：

{mismatch_lines}

敏感度檢查是將這些股票年度的事件從殖利率計算移除，再與使用已清洗事件的選股結果比較；不以年度累計差額猜測／回填任何除息事件金額。

{_markdown_table(selected_count_summary.reset_index(), ['variant', 'signals', 'requested', 'selected'], digits=0)}

{_markdown_table(sensitivity_summary, ['variant', 'signals_changed', 'selected_disputed_code_appearances', 'usable_disputed_events'], digits=0)}

`usable_disputed_events` 是各版本每次訊號回看窗內可用的差異股票年度正股利事件筆數（版本間可能重複）；本次 top-50／top-30 選中集合未因排除上述事件而改變。年度差額未回填，且市值前 150 的排序不依賴股利。

### 市值關係抽樣檢查

由 `{cap['source']}` 的 2017 未調整股價匯出，檢查 {cap['sample_rows']:,} 筆等距抽樣資料；按「未調整收盤價 × 流通在外股數（千股）÷ 1,000」計算百萬元市值。抽樣相對差異絕對值：中位數 {cap['median_abs_relative_error_pct']:.4f}%，P90 {cap['p90_abs_relative_error_pct']:.4f}%，P99 {cap['p99_abs_relative_error_pct']:.4f}%，最大 {cap['max_abs_relative_error_pct']:.4f}%。市值欄以百萬元整數輸出會造成四捨五入差異；關係大致相符，但尾端個案仍需欄位字典核實。

### 歷史上市、下市候選與零成交紀錄

- 以「TSE 市場＋四位數 1xxx～8xxx 代碼」作普通股操作性代理，共見 {coverage['common_code_count']:,} 個歷史代碼；訊號日只使用當日存在、正價格、正市值且成交量大於零的紀錄，沒有用目前仍上市名單篩選。
- 有 {coverage['terminal_code_count']:,} 個代理代碼的最後一筆價格早於資料終點 {coverage['price_date_end'].date()}；其中 {coverage['terminal_over_365d_count']:,} 個早於資料終點一年以上。這些是「歷史資料中止」候選，不等同已核實下市名單；下市補償／清算價不在資料中。
- 原始交易狀態旗標計數：{status_text}。在上述 TSE 普通股代理中另有 {coverage['zero_volume_rows']:,} 列零成交量資料（按年：{zero_volume_years}）；輸入沒有明確停牌代碼欄。零成交／缺少當日列不下單，既有持倉以最後可觀察調整價暫估並標記該日報酬未知；沒有把缺列報酬填成 0。下市最後估值、長期停牌及停牌期間實際變現仍無法驗證。
- 價格／股利／基準必要數值欄位的非空但無法轉成數值筆數：{diagnostics['invalid_numeric_values']}。

### 股價與 0056 報酬含息口徑

0056 來源報酬與未調整收盤價變動率可比較 {benchmark['price_return_comparable']:,} 日，其中 {benchmark['price_return_matches']:,} 日在 ±0.01 個百分點內相符；有股息事件列的 {benchmark['cash_distribution_rows']:,} 筆，以事件日假設除息日加現金股息後相符 {benchmark['cash_adjusted_matches']:,} 筆。這是診斷，不足以確認報酬欄含息與否或事件日期語意。

股票調整價另以 {adjusted_stock['matched_event_count']:,} 筆同時有除息日及前一交易日價格的正股利事件作事件日診斷；調整價報酬比未調整價報酬更接近「原始收盤價加股利」試算的事件有 {adjusted_stock['adjusted_closer_to_cash_adjusted_count']:,} 筆。中位絕對誤差分別為調整價 {adjusted_stock['median_adjusted_abs_error_pct']:.4f}、未調整價 {adjusted_stock['median_unadjusted_abs_error_pct']:.4f} 個百分點。此為數值線索，事件日欄位語意及 TEJ 調整因子仍待人工確認，不能據此判定調整價已含息。

策略日報酬以 **調整後收盤價比例變化** 作為暫定總報酬代理；調整因子是否正確反映股利／公司行動尚未核實。正式追蹤誤差及與 0056 報酬差因此**不計算、不宣稱已完成**。

#### TEJ Pro 人工確認表與欄位

下列名稱是依工作區匯出目錄及欄位辨識的資料類型；TEJ Pro 中正式表名／查詢代碼須由使用者登入後抄錄，不由程式猜定。

| TEJ Pro 資料表／匯出類型 | 人工核對欄位 | 需要確認 |
| --- | --- | --- |
| 0056 歷史日價／報酬 (`0056DataExport`) | `年月日`、`收盤價(元)`、`報酬率％`、`報酬率-Ln` | 報酬定義、日界、是否扣息／含息、是否另有調整因子 |
| 0056 現金股息 (`0056DataExport`) | `年月日`、`現金股息`、`幣別` | `年月日` 是公告日、除息日或其他事件日；分配再投資口徑 |
| 個股調整後日價 (`DataExport(已調整股價)`) | `代號`、`年月日`、`收盤價(元)`、`報酬率％` | 現金股利、股票股利、拆併股與權利事件的調整規則及因子基準日 |
| 個股未調整日價 (`DataExport(未調整股價)`) | `代號`、`年月日`、`收盤價(元)`、`報酬率％`、`報酬率-Ln`、`流通在外股數(千股)`、`市值(百萬元)` | 報酬欄是否價格報酬；股數／市值口徑和歷史修訂 |
| 現金股利事件 (`DataExport(現金股利)`) | `Q1～Q4_現金股利(元)`、`Q1～Q4_除息公告日`、`Q1～Q4_除息日`、`SD_除息公告日`、`SD_除息日`、`累計_現金股利(元)` | 公告日期可得時間、日期／年度語意、修訂歷史及累計與事件關係 |

詳列人工檢查步驟見 `verification/TEJ_PRO_MANUAL_CHECKLIST.md`。

## 2. 策略規則與暫定執行假設

- 2017 年為暖身期；2017 年 12 月最後交易日收盤後產生初始訊號，下一個交易日執行，投資組合日序列由 2018 年首個執行日開始。
- 每年 6 月／12 月最後一個資料交易日收盤後選股，下一個交易日收盤價作成交代理；訊號日與成交日分離。
- 股票池以當日 TSE、四位數 1xxx～8xxx 代碼、正未調整收盤價／市值及正成交量近似上市普通股，再取未調整市值前 150。資料沒有正式證券種類主檔，無法完全排除所有非普通股。
- 以過去 12 個月 PIT 可用候選日**嚴格早於訊號日**的正現金股利總和除以當日未調整收盤價；不使用盈餘分派年度、不把缺失金額當零。與訊號窗重疊但公告日期無效／缺失或金額缺失者不參與排序。
- V1 持有殖利率最高 50 檔；V2 在 2022 年 12 月前持有 30 檔，自 2022 年 12 月起持有 50 檔。正殖利率按比例加權；未滿目標檔數時持有較少檔，不以零股利補足。
- 另有 `V1_Jul2018`、`V2_Jul2018` 敏感度版本，從 2018-06 訊號、2018-07 下一交易日開始；除開始日及回測長度外，選股、成交、報酬、成本參數與對應 V1/V2 完全相同。
- 交易參數（均可改 `features/backtest_config.json`）：初始資金 NT${config['initial_capital_ntd']:,.0f}、手續費單邊 {config['commission_rate'] * 100:.4f}%、賣出交易稅 {config['sell_tax_rate'] * 100:.3f}%、滑價每邊 {config['slippage_bps_per_side']:.1f} bps、無風險利率年化 {config['risk_free_rate_annual']:.2%}。
- 成交需有該日正成交量、正未調整價格及 TSE 交易紀錄。未成交新標的留現金；既有不可交易持倉凍結，不假設成交。手續費／滑價／賣出稅只按實際模擬權重變化計費。
- 停牌或缺價採最後可觀察調整價作暫估市值，但該日組合報酬標為缺失；恢復報價日如跨越缺價期亦不列入有效日報酬，NAV 仍含暫估價格。此做法不是官方停牌／下市回收價。

## 3. 探索性績效（不是正式可比績效）

計算基礎為每日模擬 NAV；CAGR、波動、回撤與 Sharpe 受上述調整價及缺價估值假設影響。

{_markdown_table(metrics_table, ['版本', '累積報酬％', '年化報酬％', '年化波動％', '最大回撤％', 'Sharpe', '期末資產', '有效日報酬數', '停牌／缺列估值日'])}

### 年度報酬（探索性）

2026 年為截至 2026-11-26 的年初至今報酬（*），非完整曆年。
2018 年 V1/V2 為 1 月起完整可用期間；July2018 敏感度版本的 2018 年欄位只涵蓋 7 月起，不宜與完整曆年直接比較。

{_markdown_table(annual_table, list(annual_table.columns), digits=2)}

### 換手與交易成本

整體摘要（單邊換手定義為買賣合計換手率的一半；另列買入／賣出比率以免初始全現金建倉造成誤讀）：

{_markdown_table(turnover_report, ['variant', 'rebalance_count', 'mean_one_way_turnover_pct', 'mean_gross_turnover_pct', 'mean_buy_turnover_pct', 'mean_sell_turnover_pct', 'total_transaction_cost_ntd'])}

逐次訊號／成交日、單邊及買賣合計換手率與費用明細：

{_markdown_table(all_events[['variant', 'signal_date', 'execution_date', 'buy_turnover_pct', 'sell_turnover_pct', 'one_way_turnover_pct', 'gross_turnover_pct', 'transaction_cost_ntd']], ['variant', 'signal_date', 'execution_date', 'buy_turnover_pct', 'sell_turnover_pct', 'one_way_turnover_pct', 'gross_turnover_pct', 'transaction_cost_ntd'])}

單邊換手率 = (買入名目金額＋賣出名目金額) ÷ 2 ÷ 調倉前 NAV；買賣合計換手率 = (買入＋賣出) ÷ 調倉前 NAV。每次成本拆為手續費、賣出交易稅及滑價；程式逐筆由 NAV 扣除並驗證扣款恆等式。各版本沿用同一費率、下個交易日收盤成交代理與調整後收盤價報酬方法。

### 每日累積報酬與回撤曲線

![探索性累積報酬與回撤曲線](equity_and_drawdown.png)

曲線數列另存於 `results/equity_curves.csv`。

### 正式 0056 績效差異表（待確認格式）

正式表的數值目前皆為「待確認」，程式僅在設定檔中的報酬口徑確認旗標明確改為 `true` 後，才允許根據同日期、無缺值的策略及 0056 報酬計算總報酬差與年化追蹤誤差；此旗標目前為 `false`。

{_markdown_table(formal_comparison, ['variant', 'strategy_start_date', 'strategy_end_date', 'strategy_formal_total_return_pct', '0056_total_return_pct', 'strategy_minus_0056_return_pct', 'daily_tracking_error_pct', 'annualized_tracking_error_pct', 'status'])}

每日追蹤誤差定義為對齊後策略與 0056 每日報酬差的樣本標準差；年化追蹤誤差另以每日值乘以 `sqrt(252)` 計算。兩者目前均待含息口徑確認。正式格式另輸出為 `results/formal_benchmark_comparison.csv`。

## 4. 與 0056 季度持股快照重疊

只使用 `holdings.csv` 中實際存在的季度快照；月份沒有日級快照時間，按該月最後交易日對齊當時模擬持倉，2018 年正式區間前的快照不納入。`overlap_pct_of_strategy_holdings` 分母是**策略當期持股檔數**；Jaccard 分母是策略與 0056 持股聯集檔數。此比較不是日頻複製誤差。

{overlap_table}

逐季對照與檔數分母見 `results/holdings_overlap.csv`。

## 5. 正式驗證限制

- PIT 日期是資料格式／先後規則候選，尚未以 TEJ 欄位字典、歷史可得時間確認；更嚴格地將訊號限制在 PIT 候選日之後。
- 未調整收盤價及流通在外股數與市值抽樣關係相符，但公司行動、股數口徑及市場狀態仍待 TEJ 定義確認。
- 只有交易代碼和市場別可用，沒有完整普通股／歷史上市下市主檔；下市最後處置價缺失。長期停止報價時的 NAV 是最後價暫估。
- 調整後股價的調整因子定義與股利處理尚未確認；0056 報酬欄也未確認含息口徑。
- 成交價使用下一交易日收盤價代理；缺少逐筆成交、開盤價滑價、漲跌停可成交狀態、手續費折扣及真實容量限制。
- 因以上限制，本報告的 V1／V2 只作程式與資料流程探索；不得視為正式績效比較、投資建議或 0056 官方指數重建。

此外，2017-12 初始訊號的 12 個月窗口起點為 2016-12-29；正股利有效 PIT 候選最早只到 {diagnostics['earliest_valid_pit_date'].date()}。資料不能證明更早期間沒有公告事件，因此初始組合亦有左截／資料可得性不確定，2018 正式區間開始不會消除此初始選股限制。

## 6. 複製版與真實 0056 差異前三大原因

| 順位／原因 | 已驗證事實 | 待驗證假設 |
| --- | --- | --- |
| 1. 報酬與股利口徑 | 0056 來源報酬與未調整收盤價變動率有 {benchmark['price_return_matches']:,}/{benchmark['price_return_comparable']:,} 日相近；事件日現金股息診斷沒有相符列。 | 0056 報酬與個股調整價是否已含息、調整因子如何處理公司行動，需 TEJ Pro 欄位字典確認。 |
| 2. 成分股與調倉規則 | 本程式依歷史日市值前 150、股利殖利率排名；和季度快照重疊率依各版本見前表。 | 官方 0056 母體、資格條件、緩衝／權重上限、成分生效日可能與教學簡化規則不同；季度快照不是日級持股。 |
| 3. PIT 與成交摩擦 | PIT 正股利有缺公告／無效日期；本模擬使用下個交易日收盤價、指定手續費／滑價，並禁止零成交量成交。 | TEJ PIT 歷史可得時點、停牌／下市回收價、真實成交價格、券商折扣與容量限制仍未核實，會使複製報酬偏離。 |

## 7. 自動化測試

實際測試結果、Mutation Test 前後狀態記錄於 `verification/TEST_AND_MUTATION.md`；完整測試須在殖利率反轉 mutation 還原後全部通過。

## 輸出檔

- `results/daily_values.csv`：每日 NAV、日報酬狀態、現金權重及成本。
- `results/rebalance_events.csv`：訊號／成交日期、未成交數、換手及成本。
- `results/rebalance_holdings.csv`：每次調倉目標與成交後持股。
- `results/annual_returns.csv`：V1／V2 年度報酬。
- `results/holdings_overlap.csv`：季度快照重疊與分母數。
- `results/signal_diagnostics.csv`：每次調倉候選數、檔數及股利差異敏感度。
- `results/turnover_summary.csv`：平均單邊／買賣合計換手率及總成本。
- `results/equity_curves.csv`、`results/equity_and_drawdown.png`：每日累積報酬及回撤曲線。
- `results/formal_benchmark_comparison.csv`：正式比較欄位；目前未核實值明確標為「待確認」。
- `results/BACKTEST_REPORT.md`：本報告。
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report, encoding="utf-8")
