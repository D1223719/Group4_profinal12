from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "CSV_Output"
OUTPUT_ROOT = ROOT / "processed"
PRICE_ADJ_DIR = DATA_ROOT / "DataExport(已調整股價)"
PRICE_RAW_DIR = DATA_ROOT / "DataExport(未調整股價)"
DIVIDEND_DIR = DATA_ROOT / "DataExport(現金股利)"
ETF_DIR = DATA_ROOT / "0056DataExport"
STATUS_COLUMNS = ["注意股票(A)", "處置股票(D)", "全額交割(Y)", "市場別"]
PRICE_OUTPUT_COLUMNS = [
    "stock_code",
    "stock_name",
    "date",
    "adjusted_close_ntd",
    "unadjusted_close_ntd",
    "market_cap_ntd",
    "volume_shares",
    "turnover_value_ntd",
    *STATUS_COLUMNS,
    "price_pair_status",
    "source_adjusted_file",
    "source_unadjusted_file",
]
DIVIDEND_SLOTS = {
    "Q1": ("Q1_現金股利(元)", "Q1_除息公告日", "Q1_除息日", "Q1_股息決議董事會", "Q1_股息決議股東會"),
    "Q2": ("Q2_現金股利(元)", "Q2_除息公告日", "Q2_除息日", "Q2_股息決議董事會", "Q2_股息決議股東會"),
    "Q3": ("Q3_現金股利(元)", "Q3_除息公告日", "Q3_除息日", "Q3_股息決議董事會", "Q3_股息決議股東會"),
    "Q4": ("Q4_現金股利(元)", "Q4_除息公告日", "Q4_除息日", "Q4_股息決議董事會", "Q4_股息決議股東會"),
    "SD": ("特殊股息(元)", "SD_除息公告日", "SD_除息日", "SD_股息決議董事會", "SD_股息決議股東會"),
}
AGGREGATE_NAME_PATTERN = re.compile(
    r"(?:產業(?:分類|別|合計|總計)|基金總規模|基金規模|總規模|總資產|資產總計|其他資產|"
    r"應收股利|投資組合總計|現金部位|未分類|^合計$|^總計$|TOTAL|SECTOR)",
    re.I,
)


def is_nonempty(value: Any) -> bool:
    return pd.notna(value) and str(value).strip() != ""


def parse_date_value(value: Any) -> pd.Timestamp | pd.NaT:
    if not is_nonempty(value):
        return pd.NaT
    text = str(value).strip()
    if re.fullmatch(r"\d{8}", text):
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return pd.to_datetime(text, errors="coerce", format="mixed")


def format_date(value: Any) -> str:
    parsed = parse_date_value(value)
    return "" if pd.isna(parsed) else parsed.strftime("%Y-%m-%d")


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(
        series.astype("string").str.strip().str.replace(",", "", regex=False),
        errors="coerce",
    )


def read_tej_csv(path: Path, **kwargs: Any) -> pd.DataFrame:
    skiprows = 0
    if path.parent.name == ETF_DIR.name:
        with path.open("r", encoding="utf-8-sig") as source:
            if source.readline().startswith('"0056 元大高股息--'):
                skiprows = 1
    errors = []
    for encoding in ("utf-8-sig", "cp950"):
        try:
            return pd.read_csv(
                path,
                dtype="string",
                encoding=encoding,
                skiprows=skiprows,
                **kwargs,
            )
        except Exception as exc:
            errors.append(f"{encoding}: {type(exc).__name__}: {exc}")
    raise RuntimeError(f"無法讀取 {path.name}：" + "；".join(errors))


def md_table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(value: Any) -> str:
        return str(value).replace("|", r"\|").replace("\n", " ") if value is not None else "—"

    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(cell(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, encoding="utf-8", na_rep="")


def merge_prices() -> dict[str, Any]:
    adjusted_files = {path.name: path for path in PRICE_ADJ_DIR.glob("*DataExport.csv")}
    unadjusted_files = {path.name: path for path in PRICE_RAW_DIR.glob("*DataExport.csv")}
    expected_names = sorted(set(adjusted_files) | set(unadjusted_files))
    if not expected_names:
        raise FileNotFoundError("找不到年度調整後／未調整股價 CSV。")

    output_path = OUTPUT_ROOT / "prices.csv"
    if output_path.exists():
        output_path.unlink()
    metrics: dict[str, Any] = {
        "files": [],
        "input_adjusted_rows": 0,
        "input_unadjusted_rows": 0,
        "output_rows": 0,
        "paired_rows": 0,
        "adjusted_only_rows": 0,
        "unadjusted_only_rows": 0,
        "duplicate_keys": 0,
        "invalid_keys": 0,
        "metric_mismatches": Counter(),
        "missing_values": Counter(),
        "zero_volume_rows": 0,
        "pair_status_counts": Counter(),
        "trading_dates": set(),
        "stock_codes": set(),
    }

    for name in expected_names:
        if name not in adjusted_files or name not in unadjusted_files:
            raise RuntimeError(f"調整後／未調整股價缺少配對年度檔：{name}")

        adjusted = read_tej_csv(
            adjusted_files[name],
            usecols=[
                "代號", "名稱", "年月日", "收盤價(元)", "成交量(千股)",
                "市值(百萬元)", "成交值(千元)",
            ],
        )
        unadjusted = read_tej_csv(
            unadjusted_files[name],
            usecols=[
                "代號", "名稱", "年月日", "收盤價(元)", "成交量(千股)",
                "市值(百萬元)", "成交值(千元)", *STATUS_COLUMNS,
            ],
        )
        metrics["input_adjusted_rows"] += len(adjusted)
        metrics["input_unadjusted_rows"] += len(unadjusted)

        for frame in (adjusted, unadjusted):
            frame["代號"] = frame["代號"].astype("string").str.strip()
            frame["_date"] = frame["年月日"].map(format_date)
            metrics["invalid_keys"] += int(
                (frame["代號"].isna() | frame["代號"].eq("") | frame["_date"].eq("")).sum()
            )

        key = ["代號", "_date"]
        metrics["duplicate_keys"] += int(adjusted.duplicated(key).sum())
        metrics["duplicate_keys"] += int(unadjusted.duplicated(key).sum())
        if metrics["invalid_keys"] or metrics["duplicate_keys"]:
            raise RuntimeError(
                f"{name} 有無效或重複合併鍵；無效鍵累計 {metrics['invalid_keys']}，"
                f"重複鍵累計 {metrics['duplicate_keys']}，未輸出價格檔。"
            )

        adjusted = adjusted.rename(
            columns={
                "名稱": "stock_name_adjusted",
                "收盤價(元)": "adjusted_close_raw",
                "成交量(千股)": "adjusted_volume_raw",
                "市值(百萬元)": "adjusted_market_cap_raw",
                "成交值(千元)": "adjusted_turnover_raw",
            }
        )
        unadjusted = unadjusted.rename(
            columns={
                "名稱": "stock_name_unadjusted",
                "收盤價(元)": "unadjusted_close_raw",
                "成交量(千股)": "unadjusted_volume_raw",
                "市值(百萬元)": "unadjusted_market_cap_raw",
                "成交值(千元)": "unadjusted_turnover_raw",
            }
        )
        merged = adjusted.merge(
            unadjusted,
            on=key,
            how="outer",
            validate="one_to_one",
            indicator=True,
            suffixes=("_adj", "_raw"),
        )
        pair_status = merged["_merge"].map(
            {"both": "matched_one_to_one", "left_only": "adjusted_only", "right_only": "unadjusted_only"}
        )
        metrics["pair_status_counts"].update(pair_status.value_counts().to_dict())
        metrics["paired_rows"] += int((merged["_merge"] == "both").sum())
        metrics["adjusted_only_rows"] += int((merged["_merge"] == "left_only").sum())
        metrics["unadjusted_only_rows"] += int((merged["_merge"] == "right_only").sum())

        for raw_metric, adjusted_col, unadjusted_col in (
            ("成交量", "adjusted_volume_raw", "unadjusted_volume_raw"),
            ("市值", "adjusted_market_cap_raw", "unadjusted_market_cap_raw"),
            ("成交值", "adjusted_turnover_raw", "unadjusted_turnover_raw"),
        ):
            left = merged[adjusted_col].astype("string").str.strip()
            right = merged[unadjusted_col].astype("string").str.strip()
            both_present = left.notna() & right.notna()
            metrics["metric_mismatches"][raw_metric] += int(
                (both_present & left.ne(right)).sum()
            )

        result = pd.DataFrame(
            {
                "stock_code": merged["代號"],
                "stock_name": merged["stock_name_unadjusted"].combine_first(merged["stock_name_adjusted"]),
                "date": merged["_date"],
                "adjusted_close_ntd": numeric(merged["adjusted_close_raw"]),
                "unadjusted_close_ntd": numeric(merged["unadjusted_close_raw"]),
                "market_cap_ntd": numeric(merged["unadjusted_market_cap_raw"]) * 1_000_000,
                "volume_shares": numeric(merged["unadjusted_volume_raw"]) * 1_000,
                "turnover_value_ntd": numeric(merged["unadjusted_turnover_raw"]) * 1_000,
                "注意股票(A)": merged["注意股票(A)"],
                "處置股票(D)": merged["處置股票(D)"],
                "全額交割(Y)": merged["全額交割(Y)"],
                "市場別": merged["市場別"],
                "price_pair_status": pair_status,
                "source_adjusted_file": name,
                "source_unadjusted_file": name,
            },
            columns=PRICE_OUTPUT_COLUMNS,
        )
        metrics["output_rows"] += len(result)
        metrics["zero_volume_rows"] += int(result["volume_shares"].eq(0).sum())
        metrics["trading_dates"].update(result["date"].dropna().astype(str))
        metrics["stock_codes"].update(result["stock_code"].dropna().astype(str))
        metrics["missing_values"].update(result.isna().sum().to_dict())
        result.to_csv(
            output_path,
            index=False,
            encoding="utf-8",
            mode="a",
            header=not output_path.exists(),
            na_rep="",
        )
        metrics["files"].append(
            {
                "year": name.removesuffix("DataExport.csv"),
                "adjusted_rows": len(adjusted),
                "unadjusted_rows": len(unadjusted),
                "merged_rows": len(result),
                "matched": int((merged["_merge"] == "both").sum()),
                "adjusted_only": int((merged["_merge"] == "left_only").sum()),
                "unadjusted_only": int((merged["_merge"] == "right_only").sum()),
                "date_min": result["date"].min(),
                "date_max": result["date"].max(),
            }
        )

    metrics["trading_dates"] = pd.DatetimeIndex(
        pd.to_datetime(sorted(metrics["trading_dates"]), errors="coerce").dropna().unique()
    ).sort_values()
    return metrics


def next_trading_day(announcement: pd.Timestamp, trading_dates: pd.DatetimeIndex) -> pd.Timestamp | pd.NaT:
    index = trading_dates.searchsorted(announcement, side="right")
    return trading_dates[index] if index < len(trading_dates) else pd.NaT


def process_dividends(
    trading_dates: pd.DatetimeIndex,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    event_rows: list[dict[str, Any]] = []
    reconciliation_rows: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {
        "input_files": [],
        "input_rows": 0,
        "event_output_rows": 0,
        "empty_slots_skipped": 0,
        "status_counts": Counter(),
        "announcement_status_counts": Counter(),
        "missing_values": Counter(),
        "reconciliation_counts": Counter(),
        "year_counts": Counter(),
        "stock_years": 0,
        "announcement_dates": [],
        "pit_dates": [],
    }

    for path in sorted(DIVIDEND_DIR.glob("*DataExport.csv")):
        frame = read_tej_csv(path)
        metrics["input_files"].append(path.name)
        metrics["input_rows"] += len(frame)
        filename_year = path.stem.replace("DataExport", "")
        for row_number, row in frame.iterrows():
            stock_code = str(row.get("代號", "")).strip()
            stock_name = row.get("名稱", "")
            fiscal_year = str(row.get("盈餘分派_年度", "")).strip()
            if not fiscal_year:
                fiscal_year = filename_year
            annual_raw = row.get("累計_現金股利(元)", pd.NA)
            annual_amount = pd.to_numeric(pd.Series([annual_raw]), errors="coerce").iloc[0]
            row_amounts: list[float] = []
            unknown_event_amounts = 0

            for slot, fields in DIVIDEND_SLOTS.items():
                amount_col, announcement_col, ex_date_col, board_col, shareholder_col = fields
                raw_values = [row.get(column, pd.NA) for column in fields]
                amount_raw = raw_values[0]
                amount = pd.to_numeric(pd.Series([amount_raw]), errors="coerce").iloc[0]
                announcement = parse_date_value(raw_values[1])
                ex_date = parse_date_value(raw_values[2])
                board_date = parse_date_value(raw_values[3])
                shareholder_date = parse_date_value(raw_values[4])
                has_any_value = any(is_nonempty(value) for value in raw_values)

                if not has_any_value:
                    metrics["empty_slots_skipped"] += 1
                    continue
                if pd.notna(amount):
                    row_amounts.append(float(amount))
                    amount_status = "explicit_zero" if float(amount) == 0 else (
                        "negative_review" if float(amount) < 0 else "positive"
                    )
                else:
                    amount_status = "missing" if not is_nonempty(amount_raw) else "invalid_numeric"
                    unknown_event_amounts += 1

                if not is_nonempty(raw_values[1]):
                    announcement_status = "missing_announcement_date"
                elif pd.isna(announcement):
                    announcement_status = "invalid_announcement_date"
                elif pd.notna(ex_date) and announcement > ex_date:
                    announcement_status = "announcement_after_ex_date"
                elif pd.isna(ex_date):
                    announcement_status = "valid_date_but_ex_date_missing"
                else:
                    announcement_status = "candidate_valid_pending_TEJ_confirmation"

                pit_date = pd.NaT
                pit_status = announcement_status
                if announcement_status == "candidate_valid_pending_TEJ_confirmation":
                    pit_date = next_trading_day(announcement, trading_dates)
                    pit_status = (
                        "next_trading_day_candidate_pending_TEJ_confirmation"
                        if pd.notna(pit_date)
                        else "calendar_out_of_range"
                    )

                event_rows.append(
                    {
                        "stock_code": stock_code,
                        "stock_name": stock_name,
                        "source_fiscal_year": fiscal_year,
                        "payout_slot": slot,
                        "cash_dividend_ntd_per_share": amount,
                        "dividend_amount_status": amount_status,
                        "announcement_date": "" if pd.isna(announcement) else announcement.strftime("%Y-%m-%d"),
                        "ex_date": "" if pd.isna(ex_date) else ex_date.strftime("%Y-%m-%d"),
                        "board_resolution_date": "" if pd.isna(board_date) else board_date.strftime("%Y-%m-%d"),
                        "shareholder_resolution_date": "" if pd.isna(shareholder_date) else shareholder_date.strftime("%Y-%m-%d"),
                        "announcement_date_status": announcement_status,
                        "pit_available_date_candidate": "" if pd.isna(pit_date) else pit_date.strftime("%Y-%m-%d"),
                        "pit_status": pit_status,
                        "source_file": path.name,
                        "source_row_number": row_number + 2,
                        "source_amount_column": amount_col,
                        "source_announcement_column": announcement_col,
                        "source_ex_date_column": ex_date_col,
                        "source_board_resolution_column": board_col,
                        "source_shareholder_resolution_column": shareholder_col,
                    }
                )
                metrics["status_counts"][amount_status] += 1
                metrics["announcement_status_counts"][announcement_status] += 1
                metrics["year_counts"][f"{fiscal_year}-{slot}"] += 1
                if announcement_status == "candidate_valid_pending_TEJ_confirmation":
                    metrics["announcement_dates"].append(announcement)
                if pd.notna(pit_date):
                    metrics["pit_dates"].append(pit_date)

            metrics["stock_years"] += 1
            if is_nonempty(annual_raw) and pd.notna(annual_amount):
                if unknown_event_amounts:
                    reconciliation_status = "quarter_amount_incomplete"
                    difference = pd.NA
                    quarterly_sum = pd.NA
                else:
                    quarterly_sum = sum(row_amounts)
                    difference = float(quarterly_sum - float(annual_amount))
                    reconciliation_status = (
                        "match_within_0.01"
                        if abs(difference) <= 0.01
                        else "mismatch_review"
                    )
            elif not is_nonempty(annual_raw):
                reconciliation_status = "annual_total_missing"
                difference = pd.NA
                quarterly_sum = sum(row_amounts) if not unknown_event_amounts else pd.NA
            else:
                reconciliation_status = "annual_total_invalid"
                difference = pd.NA
                quarterly_sum = pd.NA
            metrics["reconciliation_counts"][reconciliation_status] += 1
            reconciliation_rows.append(
                {
                    "stock_code": stock_code,
                    "stock_name": stock_name,
                    "source_fiscal_year": fiscal_year,
                    "annual_cumulative_ntd_per_share": annual_amount,
                    "sum_of_nonannual_slot_amounts": quarterly_sum,
                    "difference_quarter_sum_minus_annual": difference,
                    "event_slots_with_missing_amount": unknown_event_amounts,
                    "reconciliation_status": reconciliation_status,
                    "source_file": path.name,
                    "source_row_number": row_number + 2,
                }
            )

    events = pd.DataFrame(event_rows)
    reconciliation = pd.DataFrame(reconciliation_rows)
    metrics["event_output_rows"] = len(events)
    if not events.empty:
        metrics["missing_values"] = events.isna().sum().to_dict()
        metrics["future_announcement_dates"] = int(
            pd.to_datetime(events["announcement_date"], errors="coerce").gt(pd.Timestamp.now().normalize()).sum()
        )
    return events, reconciliation, metrics


def process_benchmark() -> tuple[pd.DataFrame, dict[str, Any]]:
    price_frames = []
    dividend_frames = []
    file_records = []
    for path in sorted(ETF_DIR.glob("*.csv")):
        frame = read_tej_csv(path)
        columns = set(frame.columns.astype(str))
        if {"年月日", "收盤價(元)", "報酬率％"}.issubset(columns):
            selected = frame[["年月日", "收盤價(元)", "報酬率％"]].copy()
            log_column = "報酬率-Ln"
            selected["reported_log_return_pct"] = (
                numeric(frame[log_column]) if log_column in columns else pd.NA
            )
            selected["date"] = selected["年月日"].map(format_date)
            selected["close_ntd"] = numeric(selected["收盤價(元)"])
            selected["reported_return_pct"] = numeric(selected["報酬率％"])
            selected["source_file"] = path.name
            price_frames.append(
                selected[["date", "close_ntd", "reported_return_pct", "reported_log_return_pct", "source_file"]]
            )
            file_records.append([path.name, "0056日價／報酬"])
        elif {"年月日", "現金股息"}.issubset(columns):
            selected = frame[["年月日", "現金股息"]].copy()
            selected["date"] = selected["年月日"].map(format_date)
            selected["distribution_amount_ntd_per_share"] = numeric(selected["現金股息"])
            selected["source_file"] = path.name
            dividend_frames.append(
                selected[["date", "distribution_amount_ntd_per_share", "source_file"]]
            )
            file_records.append([path.name, "0056現金股息"])
        else:
            file_records.append([path.name, "歷史持股／其他"])

    if not price_frames:
        raise RuntimeError("0056DataExport 中找不到含日期、收盤價及報酬率的日價資料。")
    benchmark = pd.concat(price_frames, ignore_index=True)
    benchmark["date"] = pd.to_datetime(benchmark["date"], errors="coerce")
    benchmark = benchmark.sort_values(["date", "source_file"], kind="stable").reset_index(drop=True)
    duplicate_dates = int(benchmark["date"].duplicated(keep=False).sum())
    benchmark["close_to_close_price_return_pct"] = benchmark["close_ntd"].pct_change() * 100
    benchmark["source_minus_close_return_pct"] = (
        benchmark["reported_return_pct"] - benchmark["close_to_close_price_return_pct"]
    )
    valid_return = benchmark["source_minus_close_return_pct"].notna()
    close_return_matches = int(
        (benchmark.loc[valid_return, "source_minus_close_return_pct"].abs() <= 0.01).sum()
    )
    event_date_matches = 0
    event_date_close_matches = 0
    event_date_cash_adjusted_matches = 0
    distribution_duplicate_dates = 0
    distribution_record_count = 0
    if dividend_frames:
        distributions = pd.concat(dividend_frames, ignore_index=True)
        distributions["date"] = pd.to_datetime(distributions["date"], errors="coerce")
        distribution_record_count = len(distributions)
        distribution_duplicate_dates = int(distributions["date"].duplicated(keep=False).sum())
        event_amounts = distributions.groupby("date", dropna=False).agg(
            distribution_amount_ntd_per_share=("distribution_amount_ntd_per_share", "sum"),
            distribution_record_count=("distribution_amount_ntd_per_share", "size"),
        )
        benchmark = benchmark.merge(event_amounts, how="left", left_on="date", right_index=True)
        event_rows = benchmark["distribution_record_count"].fillna(0).gt(0)
        event_date_matches = int((event_rows & valid_return).sum())
        event_date_close_matches = int(
            (
                event_rows
                & valid_return
                & benchmark["source_minus_close_return_pct"].abs().le(0.01)
            ).sum()
        )
        previous_close = benchmark["close_ntd"].shift(1)
        cash_adjusted_return = (
            (benchmark["close_ntd"] + benchmark["distribution_amount_ntd_per_share"])
            / previous_close
            - 1
        ) * 100
        event_date_cash_adjusted_matches = int(
            (
                event_rows
                & valid_return
                & (benchmark["reported_return_pct"] - cash_adjusted_return).abs().le(0.01)
            ).sum()
        )
    else:
        benchmark["distribution_amount_ntd_per_share"] = pd.NA
        benchmark["distribution_record_count"] = pd.NA

    benchmark["date"] = benchmark["date"].dt.strftime("%Y-%m-%d")
    output = benchmark[
        [
            "date",
            "close_ntd",
            "reported_return_pct",
            "reported_log_return_pct",
            "close_to_close_price_return_pct",
            "source_minus_close_return_pct",
            "distribution_amount_ntd_per_share",
            "distribution_record_count",
            "source_file",
        ]
    ].copy()
    metrics = {
        "input_rows": len(output),
        "duplicate_dates": duplicate_dates,
        "close_return_comparable_rows": int(valid_return.sum()),
        "close_return_matches": close_return_matches,
        "event_date_matches": event_date_matches,
        "event_date_close_matches": event_date_close_matches,
        "event_date_cash_adjusted_matches": event_date_cash_adjusted_matches,
        "distribution_rows": distribution_record_count,
        "distribution_duplicate_dates": distribution_duplicate_dates,
        "date_min": output["date"].min(),
        "date_max": output["date"].max(),
        "missing_values": output.isna().sum().to_dict(),
        "files": file_records,
    }
    return output, metrics


def clean_holdings(price_stock_codes: set[str]) -> tuple[pd.DataFrame, dict[str, Any]]:
    input_rows = 0
    kept_frames = []
    exclusion_counts: Counter[str] = Counter()
    exclusion_samples: dict[str, set[str]] = defaultdict(set)
    source_files = []
    for path in sorted(ETF_DIR.glob("*.csv")):
        frame = read_tej_csv(path)
        columns = set(frame.columns.astype(str))
        needed = {"年月", "標的碼", "標的名稱", "投資比率％"}
        if not needed.issubset(columns):
            continue
        source_files.append(path.name)
        input_rows += len(frame)
        code = frame["標的碼"].astype("string").str.strip()
        name = frame["標的名稱"].astype("string").str.strip()
        aggregate_name = name.str.contains(AGGREGATE_NAME_PATTERN, na=False)
        code_like_security = code.str.fullmatch(r"\d{4,6}[A-Z]?", na=False)
        exclusion_reason = pd.Series("", index=frame.index, dtype="string")
        exclusion_reason.loc[aggregate_name] = "aggregate_or_non_equity_name"
        exclusion_reason.loc[~aggregate_name & ~code_like_security] = "non_security_or_unrecognized_code"
        keep = exclusion_reason.eq("")
        exclusion_counts.update(exclusion_reason.loc[~keep].value_counts().to_dict())
        for index in frame.index[~keep]:
            reason = exclusion_reason.loc[index]
            label = f"{code.loc[index]} {name.loc[index]}".strip()
            if len(exclusion_samples[reason]) < 8:
                exclusion_samples[reason].add(label)
        selected = frame.loc[keep].copy()
        selected["snapshot_month"] = selected["年月"].map(
            lambda value: "" if pd.isna(parse_date_value(value)) else parse_date_value(value).strftime("%Y-%m")
        )
        selected["stock_code"] = code.loc[keep]
        selected["stock_name"] = name.loc[keep]
        selected["investment_shares"] = numeric(selected["投資股數(千股)"]) * 1_000
        selected["investment_ratio_pct"] = numeric(selected["投資比率％"])
        selected["investment_value_ntd"] = numeric(selected["投資金額(千元)"]) * 1_000
        selected["holding_pct_of_float"] = numeric(selected["持股數/流通在外股數%"])
        selected["individual_month_return_pct"] = numeric(selected["個股月報酬率％"])
        selected["isin"] = selected["ISIN"].astype("string").str.strip()
        selected["source_file"] = path.name
        selected["source_row_number"] = selected.index + 3
        kept_frames.append(
            selected[
                [
                    "snapshot_month", "stock_code", "stock_name", "investment_shares",
                    "investment_ratio_pct", "investment_value_ntd", "holding_pct_of_float",
                    "individual_month_return_pct", "isin", "source_file", "source_row_number",
                ]
            ]
        )

    holdings = pd.concat(kept_frames, ignore_index=True) if kept_frames else pd.DataFrame()
    if not holdings.empty:
        duplicate_keys = int(holdings.duplicated(["snapshot_month", "stock_code"]).sum())
        price_unmatched_codes = set(holdings["stock_code"].dropna().astype(str)) - price_stock_codes
        snapshot_rows = []
        for period, group in holdings.groupby("snapshot_month", sort=True):
            weight = group["investment_ratio_pct"]
            snapshot_rows.append(
                {
                    "snapshot_month": period,
                    "security_count": group["stock_code"].nunique(),
                    "rows": len(group),
                    "weight_nonmissing": int(weight.notna().sum()),
                    "weight_sum_pct": weight.sum(min_count=1),
                    "missing_investment_value": int(group["investment_value_ntd"].isna().sum()),
                }
            )
        snapshots = pd.DataFrame(snapshot_rows)
    else:
        duplicate_keys = 0
        price_unmatched_codes = set()
        snapshots = pd.DataFrame()
    metrics = {
        "input_rows": input_rows,
        "output_rows": len(holdings),
        "excluded_rows": input_rows - len(holdings),
        "exclusion_counts": exclusion_counts,
        "exclusion_samples": exclusion_samples,
        "source_files": source_files,
        "duplicate_snapshot_stock_keys": duplicate_keys,
        "unmatched_price_security_codes": sorted(price_unmatched_codes),
        "missing_values": holdings.isna().sum().to_dict() if not holdings.empty else {},
        "snapshots": snapshots,
    }
    return holdings, metrics


def main() -> None:
    OUTPUT_ROOT.mkdir(exist_ok=True)

    price_metrics = merge_prices()
    dividends, dividend_reconciliation, dividend_metrics = process_dividends(
        price_metrics["trading_dates"]
    )
    benchmark, benchmark_metrics = process_benchmark()
    holdings, holdings_metrics = clean_holdings(price_metrics["stock_codes"])

    write_csv(dividends, OUTPUT_ROOT / "dividends.csv")
    write_csv(benchmark, OUTPUT_ROOT / "benchmark.csv")
    write_csv(holdings, OUTPUT_ROOT / "holdings.csv")

    reconciliation_by_year = (
        dividend_reconciliation.groupby(["source_fiscal_year", "reconciliation_status"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
        if not dividend_reconciliation.empty
        else pd.DataFrame()
    )
    reconciliation_rows = (
        reconciliation_by_year.fillna(0).values.tolist()
        if not reconciliation_by_year.empty
        else []
    )

    prices_missing = price_metrics["missing_values"]
    price_file_rows = [
        [
            item["year"],
            item["adjusted_rows"],
            item["unadjusted_rows"],
            item["merged_rows"],
            item["matched"],
            item["adjusted_only"],
            item["unadjusted_only"],
            f"{item['date_min']} ～ {item['date_max']}",
        ]
        for item in price_metrics["files"]
    ]
    snapshot_rows = []
    if not holdings_metrics["snapshots"].empty:
        for _, row in holdings_metrics["snapshots"].iterrows():
            snapshot_rows.append(
                [
                    row["snapshot_month"],
                    int(row["security_count"]),
                    int(row["rows"]),
                    f"{int(row['weight_nonmissing'])}/{int(row['rows'])}",
                    f"{row['weight_sum_pct']:.2f}%" if pd.notna(row["weight_sum_pct"]) else "缺失",
                ]
            )

    mismatch_rows = []
    if not dividend_reconciliation.empty:
        mismatches = dividend_reconciliation[
            dividend_reconciliation["reconciliation_status"] == "mismatch_review"
        ]
        for _, row in mismatches.iterrows():
            mismatch_rows.append(
                [
                    row["source_fiscal_year"],
                    row["stock_code"],
                    row["stock_name"],
                    f"{row['annual_cumulative_ntd_per_share']:.6f}",
                    f"{row['sum_of_nonannual_slot_amounts']:.6f}",
                    f"{row['difference_quarter_sum_minus_annual']:.6f}",
                ]
            )

    recon_counts = dividend_metrics["reconciliation_counts"]
    mismatch_count = int(recon_counts.get("mismatch_review", 0))
    incomplete_count = int(recon_counts.get("quarter_amount_incomplete", 0))
    matched_count = int(recon_counts.get("match_within_0.01", 0))
    announcements = pd.DatetimeIndex(dividend_metrics["announcement_dates"])
    earliest_announcement = announcements.min() if len(announcements) else pd.NaT
    latest_announcement = announcements.max() if len(announcements) else pd.NaT
    first_rebalance = pd.Timestamp("2017-06-01")
    first_lookback_start = first_rebalance - pd.DateOffset(months=12)
    has_full_2017_lookback = pd.notna(earliest_announcement) and earliest_announcement <= first_lookback_start

    match_rate = (
        benchmark_metrics["close_return_matches"] / benchmark_metrics["close_return_comparable_rows"]
        if benchmark_metrics["close_return_comparable_rows"]
        else 0
    )
    event_match_rate = (
        benchmark_metrics["event_date_close_matches"] / benchmark_metrics["event_date_matches"]
        if benchmark_metrics["event_date_matches"]
        else 0
    )
    report = [
        "# 第四組 0056 ETF 複製策略－資料前處理報告",
        "",
        f"- 實際執行日期：{pd.Timestamp.now().strftime('%Y-%m-%d')}",
        "- 程式：`app/prepare_data.py`；輸入僅讀取 `CSV_Output/`，輸出寫入 `processed/`。",
        "- 未修改原始 CSV、未填補股利缺失值、未執行策略回測。",
        "",
        "## 執行摘要",
        "",
        f"- 調整後股價 {price_metrics['input_adjusted_rows']:,} 列、未調整股價 {price_metrics['input_unadjusted_rows']:,} 列；合併後 {price_metrics['output_rows']:,} 列。",
        f"- 代號＋日期唯一鍵重複數：{price_metrics['duplicate_keys']}；無效鍵數：{price_metrics['invalid_keys']}；一對一配對 {price_metrics['paired_rows']:,} 列，僅調整後 {price_metrics['adjusted_only_rows']:,} 列、僅未調整 {price_metrics['unadjusted_only_rows']:,} 列。",
        f"- 股利來源 {len(dividend_metrics['input_files'])} 個檔案、{dividend_metrics['input_rows']:,} 列；轉為 {dividend_metrics['event_output_rows']:,} 筆已記錄事件槽位；完全空白槽位略過 {dividend_metrics['empty_slots_skipped']:,} 個。",
        f"- 0056 基準日價與報酬 {benchmark_metrics['input_rows']:,} 列，日期 {benchmark_metrics['date_min']} ～ {benchmark_metrics['date_max']}；歷史持股原始 {holdings_metrics['input_rows']:,} 列，清洗後 {holdings_metrics['output_rows']:,} 列。",
        "",
        "## 1. 調整後／未調整股價整合",
        "",
        "合併鍵為文字型股票代號及標準化日期（YYYY-MM-DD），每年度以 pandas `validate=one_to_one` 驗證；未刪除任何配對外資料。價格來源單位欄名推定：收盤價為元；市值百萬元換算為元；成交量千股換算為股；成交值千元換算為元。",
        "",
        md_table(
            ["年度", "調整後原始列", "未調整原始列", "輸出列", "鍵配對", "僅調整後", "僅未調整", "日期範圍"],
            price_file_rows,
        ),
        "",
        f"成交量與成交值的調整後／未調整來源值字串差異分別為 {price_metrics['metric_mismatches']['成交量']:,}／{price_metrics['metric_mismatches']['成交值']:,} 列；市值欄差異 {price_metrics['metric_mismatches']['市值']:,} 列。輸出市值、成交量及成交值統一採未調整來源欄（市值差異不視為鍵配對失敗）。原始狀態欄保留：{', '.join(STATUS_COLUMNS)}。零成交量保留 {price_metrics['zero_volume_rows']:,} 列；未按成交量、上市狀態或異常值篩除資料。",
        "",
        "## 2. 股利事件化、年度累計核對及 PIT",
        "",
        "Q1～Q4 與 SD 分別輸出為事件槽位；`累計_現金股利(元)`不併入 `dividends.csv`，避免與季度／特殊股利重複累加。完全空白的事件槽位不輸出；明確的 0 仍保留為 `explicit_zero`，日期或董事會／股東會欄位有值但金額空白者保留為缺失金額紀錄。",
        "",
        md_table(
            ["事件金額狀態", "筆數"],
            [[key, value] for key, value in sorted(dividend_metrics["status_counts"].items())],
        ),
        "",
        f"年度累計與可辨識 Q1～Q4＋SD 金額核對：相符（差額 ≤ 0.01 元）{matched_count:,} 筆股票年度；差異待查 {mismatch_count:,} 筆；有事件欄位但季度金額缺失 {incomplete_count:,} 筆。年度累計僅供核對，非逐筆事件欄位。",
        "",
        md_table(
            ["盈餘分派年度", *[str(column) for column in reconciliation_by_year.columns[1:]]],
            reconciliation_rows,
        ) if reconciliation_rows else "未能建立年度股利核對摘要。",
        "",
        md_table(
            ["年度", "股票代號", "名稱", "年度累計（元）", "事件金額合計（元）", "差額（元）"],
            mismatch_rows,
        ) if mismatch_rows else "未發現年度累計差異。",
        "",
        "PIT 保守規則：只把可解析且不晚於除息日的 `除息公告日`標為候選；可用日期候選為公告日之後嚴格下一個實際交易日（同日不可用）。不使用盈餘分派年度、決議日或除息日替代公告日。日期格式與先後關係檢查不等於供應商欄位語意已確認，故 `pit_status` 保留待 TEJ 欄位字典／公告時間核實；不合格或缺公告日期的 `pit_available_date_candidate` 留空。",
        f"有解析公告日的範圍：{earliest_announcement.date() if pd.notna(earliest_announcement) else '無'} ～ {latest_announcement.date() if pd.notna(latest_announcement) else '無'}；公告日期狀態計數：{dict(dividend_metrics['announcement_status_counts'])}。",
        "",
        "## 3. 0056 基準報酬及股利重複計算檢查",
        "",
        f"日報酬欄與每日收盤價變動率可比較 {benchmark_metrics['close_return_comparable_rows']:,} 列；差異在 ±0.01 個百分點內 {benchmark_metrics['close_return_matches']:,} 列（{match_rate:.2%}）。在已記錄現金股息日期中，可比較 {benchmark_metrics['event_date_matches']:,} 列，其中與單純收盤價變動相符 {benchmark_metrics['event_date_close_matches']:,} 列（{event_match_rate:.2%}）；若暫把事件日當除息日、以「收盤價＋股息」試算，與來源報酬相符 {benchmark_metrics['event_date_cash_adjusted_matches']:,} 列。",
        f"0056 股息檔有 {benchmark_metrics['distribution_rows']} 筆事件列、同日重複日期列 {benchmark_metrics['distribution_duplicate_dates']}；基準檔中重複日期列 {benchmark_metrics['duplicate_dates']}。",
        "目前將 TEJ 報酬率、收盤價變動率與股息事件分欄輸出，不把股息加進既有報酬欄，也不計算自行調整後的總報酬。`年月日`是否為除息日及 TEJ 報酬率的官方口徑仍待確認；只有在確認報酬為價格報酬後才可另外納入現金股息，避免重複計算。",
        "",
        "## 4. 0056 歷史持股清洗",
        "",
        f"輸入持股 {holdings_metrics['input_rows']:,} 列；保留 {holdings_metrics['output_rows']:,} 列；排除 {holdings_metrics['excluded_rows']:,} 列。排除原因計數：{dict(holdings_metrics['exclusion_counts'])}；代表性排除值：{ {key: sorted(values) for key, values in holdings_metrics['exclusion_samples'].items()} }。排除規則只移除名稱可辨識為產業／合計／基金規模等統計列，或標的碼不符合 4～6 位數字加可選英文字母的證券碼格式；不以是否仍上市、是否有成交或是否有 ISIN 作為刪除條件。",
        "",
        md_table(
            ["快照年月", "個股數", "保留列數", "權重非缺失", "投資比率加總"],
            snapshot_rows,
        ),
        "",
        f"清洗後重複「快照年月＋標的碼」鍵 {holdings_metrics['duplicate_snapshot_stock_keys']} 筆；未出現在股價資料的持股代碼 {len(holdings_metrics['unmatched_price_security_codes'])} 個，仍保留，代碼清單：{', '.join(holdings_metrics['unmatched_price_security_codes'][:30]) or '無'}。",
        "投資比率不做正規化、不補權重；若同一期總和不約 100%，僅列出實際總和並標待確認。欄位分母／總和差異可能來自 TEJ 欄位定義或持股列語意，不能據此自行推算。",
        "",
        "## 5. 2017 暖身期及資料品質",
        "",
        f"第一次 2017 年 6 月調整的 12 個月回看起點為 {first_lookback_start.date()}；資料中最早可解析公告日為 {earliest_announcement.date() if pd.notna(earliest_announcement) else '無'}。"
        + (
            "目前公告日期資料未覆蓋該回看起點，故 2017 年設為暖身期；依要求暫定 2018 年開始正式回測。"
            if not has_full_2017_lookback
            else "最早日期覆蓋回看起點，但仍須核實歷史資料是否完整，2017 是否可用不可僅由日期邊界判定。"
        ),
        f"股價輸出缺失值：{ {key: int(value) for key, value in prices_missing.items() if value} }。",
        f"基準輸出缺失值：{ {key: int(value) for key, value in benchmark_metrics['missing_values'].items() if value} }。",
        f"持股輸出缺失值：{ {key: int(value) for key, value in holdings_metrics['missing_values'].items() if value} }。",
        "缺失股利金額與日期未補值；輸出中分別標示 `explicit_zero`、`missing`、無公告日、無效公告日及待確認 PIT 狀態。",
        "",
        "## 尚待確認",
        "",
        "- `投資比率％` 的分母及為何部分快照總和不約 100%；此欄位尚不能視為可直接採用的組合權重。",
        "- `除息公告日`與 `年月日`（0056 股利檔）的 TEJ 欄位定義、公告時間、歷史修訂／資料可得時間；候選 PIT 日期尚非外部確認結果。",
        "- `報酬率％`及 `報酬率-Ln`是否為含息總報酬，及 0056 股利事件日是否為除息日；本次只做與收盤價變動率的實測比對，未自行加股利。",
        "- 歷史調整後收盤價的 TEJ 調整因子定義、股利是否已反映；策略計算時須選定單一總報酬口徑。",
        "- 市值、成交量及成交值的源欄位單位依欄名換算；仍應以 TEJ 欄位字典確認，尤其流通股數／特殊交易狀態定義。",
        "",
        "## 輸出檔案",
        "",
        "- `prices.csv`",
        "- `dividends.csv`",
        "- `benchmark.csv`",
        "- `holdings.csv`",
        "- `DATA_PREPROCESSING_REPORT.md`（本報告）",
        "",
        "資料處理只做格式統一、事件攤平及明確的非個股統計列排除；未執行第四組選股、殖利率計算或投資組合回測。",
        "",
    ]
    (OUTPUT_ROOT / "DATA_PREPROCESSING_REPORT.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(
        f"完成：prices={price_metrics['output_rows']:,}, "
        f"dividends={len(dividends):,}, benchmark={len(benchmark):,}, "
        f"holdings={len(holdings):,}"
    )
    print(f"報告：{OUTPUT_ROOT / 'DATA_PREPROCESSING_REPORT.md'}")


if __name__ == "__main__":
    main()
