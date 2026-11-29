from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "CSV_Output"
REPORT_PATH = ROOT / "TEJ_DATA_CHECK.md"
PRICE_FOLDERS = {"DataExport(已調整股價)", "DataExport(未調整股價)"}
DIVIDEND_FOLDER = "DataExport(現金股利)"
ETF_FOLDER = "0056DataExport"
DATE_PATTERN = re.compile(r"(日期|年月日|交易日|公告日|決議.*日|除息日|除權息日|date|^年月$)", re.I)


def nonempty(series: pd.Series) -> pd.Series:
    return series.notna() & series.astype("string").str.strip().ne("")


def read_csv(path: Path) -> tuple[pd.DataFrame | None, str | None, str | None]:
    errors = []
    skiprows = 0
    if path.parent.name == ETF_FOLDER:
        try:
            with path.open("r", encoding="utf-8-sig") as source:
                first_line = source.readline()
            if first_line.startswith('"0056 元大高股息--'):
                skiprows = 1
        except OSError as exc:
            return None, None, f"無法讀取檔頭：{exc}"
    for encoding in ("utf-8-sig", "cp950"):
        try:
            return pd.read_csv(path, dtype="string", encoding=encoding, skiprows=skiprows), encoding, None
        except Exception as exc:
            errors.append(f"{encoding}: {type(exc).__name__}: {exc}")
    return None, None, "；".join(errors)


def col_match(columns: list[str], pattern: str) -> str | None:
    return next((column for column in columns if re.search(pattern, column, re.I)), None)


def parse_date(series: pd.Series) -> pd.Series:
    text = series.astype("string").str.strip()
    compact = text.str.fullmatch(r"\d{8}", na=False)
    normalized = text.copy()
    normalized.loc[compact] = (
        text.loc[compact].str.slice(0, 4)
        + "-"
        + text.loc[compact].str.slice(4, 6)
        + "-"
        + text.loc[compact].str.slice(6, 8)
    )
    return pd.to_datetime(normalized, errors="coerce", format="mixed")


def date_summary(frame: pd.DataFrame, column: str | None) -> tuple[str, str, int, int]:
    if not column or column not in frame:
        return "—", "—", 0, 0
    valid_values = nonempty(frame[column])
    parsed = parse_date(frame.loc[valid_values, column])
    valid_dates = parsed.dropna()
    return (
        str(valid_dates.min().date()) if not valid_dates.empty else "—",
        str(valid_dates.max().date()) if not valid_dates.empty else "—",
        int(valid_dates.size),
        int(valid_values.sum() - valid_dates.size),
    )


def unit_hint(column: str) -> str:
    hints = []
    for token, description in (
        ("千股", "千股"),
        ("百萬元", "百萬元"),
        ("千元", "千元"),
        ("%", "百分比"),
        ("％", "百分比"),
        ("(元)", "元"),
        ("股數", "股／股數欄位單位待確認"),
        ("殖利率", "殖利率（欄名未標明倍率）"),
        ("報酬率", "報酬率（欄名未標明倍率）"),
    ):
        if token in column:
            hints.append(description)
    return "、".join(dict.fromkeys(hints)) if hints else "欄名未標示，待確認"


def display_columns(columns: tuple[str, ...]) -> str:
    if len(columns) <= 35:
        return ", ".join(columns)
    date_headers = [column for column in columns if re.fullmatch(r"\d{8}", column)]
    if date_headers:
        dates = [parse_date(pd.Series(date_headers)).dropna()]
        date_values = dates[0]
        date_range = (
            f"日期欄 {date_values.min().date()}～{date_values.max().date()}"
            if not date_values.empty
            else f"{len(date_headers)} 個日期欄"
        )
    else:
        date_range = ""
    shown = list(columns[:20]) + ["…中間欄位省略…"] + list(columns[-10:])
    return f"{len(columns)} 欄（{date_range}）： " + ", ".join(shown)


def md_table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(value: Any) -> str:
        text = str(value).replace("|", r"\|").replace("\n", " ")
        return text if text else "—"

    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(cell(item) for item in row) + " |" for row in rows)
    return "\n".join(lines)


def folder_category(path: Path) -> str:
    return path.parent.name


def main() -> None:
    files = sorted(DATA_ROOT.rglob("*.csv"))
    all_workspace_csvs = list(ROOT.rglob("*.csv"))
    excluded_env_csvs = [
        path for path in all_workspace_csvs if ".venv" in path.relative_to(ROOT).parts
    ]

    loaded: dict[Path, dict[str, Any]] = {}
    errors: list[list[str]] = []
    for path in files:
        frame, encoding, error = read_csv(path)
        if frame is None:
            errors.append([path.relative_to(ROOT).as_posix(), error or "讀取失敗"])
            continue
        loaded[path] = {
            "frame": frame,
            "encoding": encoding,
            "columns": [str(column).strip() for column in frame.columns],
        }

    report: list[str] = [
        "# TEJ CSV 資料檢查報告",
        "",
        f"- 檢查範圍：`{DATA_ROOT.name}/` 下所有 CSV。",
        f"- 執行日期：{pd.Timestamp.now().strftime('%Y-%m-%d')}",
        f"- 檢查到資料 CSV：{len(files)} 個；成功讀取 {len(loaded)} 個，讀取失敗 {len(errors)} 個。",
        f"- 工作區另有 `.venv` 套件測試 CSV {len(excluded_env_csvs)} 個，屬於 Python 套件，不納入 TEJ 資料檢查。",
        "- 僅讀取 CSV 並輸出本報告；不改寫或填補任何原始 CSV。",
        "",
        "## 重點結論",
        "",
    ]

    category_files: dict[str, list[Path]] = defaultdict(list)
    for path in files:
        category_files[folder_category(path)].append(path)
    report.append("實際資料 CSV 共涵蓋四類資料夾（檔案數見下表）。價格資料年份檔雖可做日期／代號結構比對，但是否足以無前視偏誤地複製 0056，仍取決於歷史成分及權重是否具備生效日期、公告時點與調整規則。請以後續各節實測欄位和缺漏率為準。")
    report.append("")

    folder_rows = []
    for category in sorted(category_files):
        members = category_files[category]
        folder_rows.append(
            [
                category,
                len(members),
                f"{sum(path.stat().st_size for path in members) / (1024 * 1024):.2f} MB",
            ]
        )
    report.extend(["## 1. 資料夾檔案數量", "", md_table(["資料夾", "CSV 檔數", "總大小"], folder_rows), ""])

    # Group identically structured files to keep the schema inventory readable.
    signatures: dict[tuple[str, ...], list[Path]] = defaultdict(list)
    for path, item in loaded.items():
        signatures[tuple(item["columns"])].append(path)
    schema_rows = []
    for columns, members in sorted(signatures.items(), key=lambda entry: (folder_category(entry[1][0]), entry[1][0].name)):
        category = folder_category(members[0])
        schema_rows.append(
            [
                category,
                f"{len(members)} 檔",
                display_columns(columns),
                "; ".join(f"{column}：{unit_hint(column)}" for column in columns if unit_hint(column) != "欄名未標示，待確認")
                or "多數欄位未標單位；詳見欄名及 TEJ 欄位字典",
            ]
        )
    report.extend(
        [
            "## 2. 欄位、格式及單位",
            "",
            "欄位清單按相同欄位結構分組；括號中的單位依欄名推定，不代表已由 TEJ 欄位字典核實。空白代表原始 CSV 空值，不會自動補值。",
            "",
            md_table(["資料類別", "檔數", "欄位（原始欄名）", "欄名可辨識的單位／解讀"], schema_rows),
            "",
        ]
    )

    if errors:
        report.extend(["### 無法讀取的檔案", "", md_table(["檔案", "錯誤"], errors), ""])

    per_file_rows = []
    yearly_rows: dict[str, list[list[Any]]] = defaultdict(list)
    missing_rows = []
    duplicate_rows = []
    anomaly_rows = []
    date_field_rows = []

    for path, item in loaded.items():
        frame: pd.DataFrame = item["frame"]
        columns = item["columns"]
        category = folder_category(path)
        date_columns = [column for column in columns if DATE_PATTERN.search(column)]
        primary_date = col_match(columns, r"^(年月日|年月|日期|交易日|date)$")
        if not primary_date and date_columns and category != DIVIDEND_FOLDER:
            primary_date = date_columns[0]
        start, end, valid_dates, invalid_dates = date_summary(frame, primary_date)
        per_file_rows.append(
            [
                path.relative_to(DATA_ROOT).as_posix(),
                len(frame),
                len(columns),
                primary_date or "無明確日期欄",
                f"{start} ～ {end}",
                f"{valid_dates:,}",
                f"{invalid_dates:,}",
                item["encoding"],
            ]
        )

        # Report date ranges and row counts grouped by calendar year in the primary event/trading date.
        distribution_year = col_match(columns, r"^盈餘分派_年度$")
        if category == DIVIDEND_FOLDER and distribution_year:
            years = frame.loc[nonempty(frame[distribution_year]), distribution_year].str.extract(r"(\d{4})", expand=False)
            for year, count in years.dropna().value_counts().sort_index().items():
                yearly_rows[category].append([path.name, int(year), int(count), "依盈餘分派年度欄"])
        elif primary_date:
            present = nonempty(frame[primary_date])
            parsed = parse_date(frame.loc[present, primary_date])
            for year, count in parsed.dropna().dt.year.value_counts().sort_index().items():
                yearly_rows[category].append([path.name, int(year), int(count), f"{start} ～ {end}"])

        missing = []
        for column in columns:
            count = int((~nonempty(frame[column])).sum())
            if count:
                missing.append((column, count, count / max(len(frame), 1)))
        if missing:
            selected = sorted(missing, key=lambda value: (-value[1], value[0]))[:12]
            missing_rows.append(
                [
                    path.relative_to(DATA_ROOT).as_posix(),
                    f"{sum(count for _, count, _ in missing):,} 空欄儲存格",
                    "; ".join(f"{column}: {count:,} ({rate:.1%})" for column, count, rate in selected),
                ]
            )

        exact_duplicates = int(frame.duplicated().sum())
        code_column = col_match(columns, r"^(代號|股票代號|證券代號|股票代碼|標的碼)$")
        key_date = col_match(columns, r"^(年月日|年月|日期|交易日)$")
        key_duplicates = 0
        if code_column and key_date:
            key_duplicates = int(frame.duplicated([code_column, key_date]).sum())
        elif category == ETF_FOLDER and key_date and "收盤價(元)" in columns:
            code_column = None
            key_duplicates = int(frame.duplicated([key_date]).sum())
        duplicate_rows.append(
            [
                path.relative_to(DATA_ROOT).as_posix(),
                exact_duplicates,
                f"{code_column}+{key_date}" if code_column and key_date else (key_date if key_date and category == ETF_FOLDER and "收盤價(元)" in columns else "無通用代號＋日期鍵"),
                key_duplicates,
            ]
        )

        negative_or_zero = []
        for column in columns:
            if re.search(r"(價格|收盤價|開盤價|最高價|最低價|成交量|成交值|股利|股息|市值)", column):
                numeric = pd.to_numeric(
                    frame[column].astype("string").str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.replace("％", "", regex=False),
                    errors="coerce",
                )
                negative_count = int((numeric < 0).sum())
                zero_count = int((numeric == 0).sum())
                if negative_count or zero_count:
                    negative_or_zero.append(f"{column}: 負值 {negative_count}、零值 {zero_count}")
        if negative_or_zero:
            anomaly_rows.append([path.relative_to(DATA_ROOT).as_posix(), "；".join(negative_or_zero)])

        for column in date_columns:
            start_d, end_d, date_count, invalid_count = date_summary(frame, column)
            if date_count or invalid_count:
                date_field_rows.append(
                    [path.relative_to(DATA_ROOT).as_posix(), column, date_count, invalid_count, f"{start_d} ～ {end_d}"]
                )

    report.extend(
        [
            "## 3. 各檔日期範圍及資料筆數",
            "",
            "每筆代表 CSV 資料列；日期範圍使用欄名可識別的主要日期欄解析。部分 0056 匯出可能是橫向日期矩陣，會另在檔案清單註明無法用一般日期欄表示。",
            "",
            md_table(["檔案", "資料列", "欄數", "主要日期欄", "日期範圍", "有效日期數", "非空但無法解析日期", "讀取編碼"], per_file_rows),
            "",
            "### 依資料類別及日期年份彙總",
            "",
        ]
    )
    for category in sorted(yearly_rows):
        rows = sorted(yearly_rows[category], key=lambda row: (row[1], row[0]))
        report.extend([f"#### {category}", "", md_table(["檔案", "日期年份", "該年資料列", "檔內日期範圍"], rows), ""])

    report.extend(
        [
            "## 4. 缺失值、重複值及異常值",
            "",
            f"- 缺失值：共 {len(missing_rows)} 個檔案至少有一欄空值；下表列出每檔空值最多的 12 欄及比例。空值的業務意義需按 TEJ 欄位定義判讀。",
            "",
            md_table(["檔案", "空值概況", "空值較多欄位（筆數／比例）"], missing_rows) if missing_rows else "未發現空值。",
            "",
            "- 重複值：完全重複列與代號＋日期候選鍵重複分開計數；股利資料如有多種分派事件，不能只憑年度鍵判定重複。",
            "",
            md_table(["檔案", "完全重複列", "候選鍵", "候選鍵重複列"], duplicate_rows),
            "",
            "- 異常值初篩：只列價格、量、股利等數值欄中的零／負值；零值可能是合理停牌／無交易或欄位代碼，負值也可能有資料定義，不直接刪除或更正。",
            "",
            md_table(["檔案", "零值／負值初篩"], anomaly_rows) if anomaly_rows else "上述數值欄未發現零值或負值。",
            "",
            "本程式未採任意統計閾值刪除價格或報酬率極端值；極端行情需結合交易制度、除權息及 TEJ 定義人工確認。",
            "",
        ]
    )

    report.extend(["## 5. 調整後與未調整股價合併檢查", ""])
    adjusted = {path.name: path for path in loaded if folder_category(path) == "DataExport(已調整股價)"}
    unadjusted = {path.name: path for path in loaded if folder_category(path) == "DataExport(未調整股價)"}
    merge_rows = []
    for name in sorted(set(adjusted) | set(unadjusted)):
        left_path, right_path = adjusted.get(name), unadjusted.get(name)
        if not left_path or not right_path:
            merge_rows.append([name, "缺少配對檔", "—", "—", "—", "無法比對"])
            continue
        left = loaded[left_path]["frame"]
        right = loaded[right_path]["frame"]
        left_cols = loaded[left_path]["columns"]
        right_cols = loaded[right_path]["columns"]
        code_col = col_match(left_cols, r"^(代號|股票代號|證券代號|股票代碼)$")
        date_col = col_match(left_cols, r"^(年月日|日期|交易日)$")
        if not code_col or not date_col or code_col not in right.columns or date_col not in right.columns:
            merge_rows.append([name, "沒有共同代號／日期欄", len(left), len(right), "—", "目前無法驗證"])
            continue
        left_keys = left[[code_col, date_col]].drop_duplicates()
        right_keys = right[[code_col, date_col]].drop_duplicates()
        joined = left_keys.merge(right_keys, on=[code_col, date_col], how="outer", indicator=True)
        both = int((joined["_merge"] == "both").sum())
        left_only = int((joined["_merge"] == "left_only").sum())
        right_only = int((joined["_merge"] == "right_only").sum())
        common_columns = sorted(set(left_cols) & set(right_cols))
        merge_rows.append(
            [
                name,
                f"可用 {code_col}+{date_col} 對齊",
                len(left),
                len(right),
                f"交集 {both:,}；僅調整後 {left_only:,}；僅未調整 {right_only:,}",
                f"共同欄位 {len(common_columns)} 欄",
            ]
        )
    report.extend(
        [
            md_table(["年份檔", "鍵檢查", "調整後列數", "未調整列數", "唯一鍵比對", "結構"], merge_rows),
            "",
            "以上只驗證相同年度檔能否以證券代號和日期結構性對齊，不代表價格數值、調整因子或報酬率定義已經核對。要計算總報酬，仍需明確確認調整價格的股利／拆併股處理方式，避免與另行加計股利重複計算。",
            "",
        ]
    )

    report.extend(["## 6. 現金股利及 PIT 時點對齊", ""])
    div_paths = [path for path in loaded if folder_category(path) == DIVIDEND_FOLDER]
    div_date_rows = [row for row in date_field_rows if Path(row[0]).parts[0] == DIVIDEND_FOLDER]
    report.append(
        md_table(["股利檔案", "日期欄", "可解析日期", "非空但無法解析", "日期範圍"], div_date_rows)
        if div_date_rows
        else "股利檔案沒有可解析的日期欄位。"
    )
    pit_rows = []
    for path in div_paths:
        frame = loaded[path]["frame"]
        cols = loaded[path]["columns"]
        announcement = [column for column in cols if re.search(r"(公告日|公告日期|公告時間|發布日|公布日)", column)]
        decision = [column for column in cols if "決議" in column]
        amount = [column for column in cols if re.search(r"(現金股利|現金股息|股利.*元|股息.*元)", column)]
        pit_rows.append(
            [
                path.name,
                ", ".join(f"{c} {int(nonempty(frame[c]).sum())}/{len(frame)}" for c in amount) or "未辨識",
                ", ".join(f"{c} {int(nonempty(frame[c]).sum())}/{len(frame)}" for c in decision) or "未辨識",
                ", ".join(f"{c} {int(nonempty(frame[c]).sum())}/{len(frame)}" for c in announcement) or "未辨識",
            ]
        )
    report.extend(
        [
            "",
            "### 股利金額、決議日、公告日欄位覆蓋",
            "",
            md_table(["年度檔", "金額欄（非空／總列數）", "決議日期欄（非空／總列數）", "公告日期欄（非空／總列數）"], pit_rows),
            "",
            "PIT 判斷：公告日可代表資料公開日期的候選欄位，但欄名和日期本身不足以確定公告的實際可交易時間；還需確認資料是否包含歷史版本／修訂，以及訊號應於公告當日收盤後或下一交易日生效。缺決議日不一定阻礙 PIT，缺公告日或公告時間則無法保證避免前視偏誤。",
            "",
        ]
    )
    future_ex_dates = []
    today = pd.Timestamp.now().normalize()
    for path in div_paths:
        frame = loaded[path]["frame"]
        for column in loaded[path]["columns"]:
            if "除息日" not in column:
                continue
            parsed = parse_date(frame[column].loc[nonempty(frame[column])]).dropna()
            future_ex_dates.extend(parsed[parsed > today].tolist())
    if future_ex_dates:
        report.extend(
            [
                f"注意：截至檢查日 {today.date()}，股利資料含晚於檢查日的除息日期，最晚至 {max(future_ex_dates).date()}；可能是預先公告的未來事件或資料修訂，須核實其公告時間及歷史版本，不能僅依目前匯出狀態回填 PIT。",
                "",
            ]
        )

    report.extend(["## 7. 0056 歷史報酬與持股資料", ""])
    etf_rows = []
    etf_holdings_evidence = []
    etf_return_evidence = []
    holdings_periods: set[str] = set()
    holdings_weight_sums: list[float] = []
    for path in sorted(path for path in loaded if folder_category(path) == ETF_FOLDER):
        frame = loaded[path]["frame"]
        cols = loaded[path]["columns"]
        date_col = col_match(cols, r"^(年月日|日期|交易日|date)$")
        start, end, valid_dates, invalid_dates = date_summary(frame, date_col)
        code_col = col_match(cols, r"^(代號|股票代號|證券代號|股票代碼)$")
        contains_etf_code = bool(code_col and frame[code_col].astype("string").str.strip().eq("0056").any())
        holding_cols = [
            column for column in cols
            if re.search(r"(成分股|持股|權重|投資股數|投資比率|投資金額)", column)
        ]
        return_cols = [
            column for column in cols
            if re.search(r"(報酬率|漲跌幅|總報酬)", column) and "個股" not in column
        ]
        wide_date_columns = [column for column in cols if re.fullmatch(r"\d{8}", column)]
        title = cols[0] if cols else ""
        etf_rows.append(
            [
                path.name,
                f"{len(frame)} 列 × {len(cols)} 欄",
                f"{start} ～ {end}" if valid_dates else ("橫向日期矩陣" if wide_date_columns else "未辨識"),
                "、".join(return_cols) or "無明確報酬欄",
                "、".join(holding_cols) or ("標題含日期矩陣，需確認列／欄意義" if wide_date_columns or "0056" in title else "無明確持股／權重欄"),
            ]
        )
        if holding_cols or wide_date_columns:
            etf_holdings_evidence.append(path.name)
        if return_cols or contains_etf_code:
            etf_return_evidence.append(path.name)
        if {"年月", "標的碼", "投資比率％"}.issubset(cols):
            month_values = frame["年月"].astype("string").str.strip()
            weight = pd.to_numeric(frame["投資比率％"], errors="coerce")
            holdings = frame.assign(_month=month_values, _weight=weight)
            monthly = holdings.groupby("_month", dropna=True).agg(
                rows=("標的碼", "size"),
                symbols=("標的碼", "nunique"),
                weight_rows=("_weight", "count"),
                weight_sum=("_weight", "sum"),
            )
            holdings_periods.update(monthly.index.astype(str))
            holdings_weight_sums.extend(monthly["weight_sum"].dropna().astype(float).tolist())
            holdings_range = f"{month_values[month_values.ne('')].min()} ～ {month_values[month_values.ne('')].max()}"
            etf_rows[-1].append(
                f"{len(monthly)} 期；成分 {monthly['symbols'].min()}～{monthly['symbols'].max()} 檔；"
                f"權重非空 {int(monthly['weight_rows'].sum())}/{int(monthly['rows'].sum())} 列；"
                f"單期權重合計 {monthly['weight_sum'].min():.2f}%～{monthly['weight_sum'].max():.2f}%"
            )
            etf_rows[-1][2] = holdings_range
        else:
            etf_rows[-1].append("—")
    etf_price_frames = [
        loaded[path]["frame"]
        for path in loaded
        if folder_category(path) == ETF_FOLDER
        and {"年月日", "收盤價(元)", "報酬率％"}.issubset(loaded[path]["columns"])
    ]
    etf_price_dates = pd.concat(
        [parse_date(frame["年月日"]) for frame in etf_price_frames],
        ignore_index=True,
    ).dropna() if etf_price_frames else pd.Series(dtype="datetime64[ns]")
    etf_dividend_frames = [
        loaded[path]["frame"]
        for path in loaded
        if folder_category(path) == ETF_FOLDER
        and {"年月日", "現金股息"}.issubset(loaded[path]["columns"])
    ]
    etf_dividend_dates = pd.concat(
        [parse_date(frame["年月日"]) for frame in etf_dividend_frames],
        ignore_index=True,
    ).dropna() if etf_dividend_frames else pd.Series(dtype="datetime64[ns]")
    ordered_periods = sorted(holdings_periods)
    if ordered_periods:
        expected_periods = pd.date_range(
            start=pd.to_datetime(ordered_periods[0] + "/01", format="mixed"),
            end=pd.to_datetime(ordered_periods[-1] + "/01", format="mixed"),
            freq="3MS",
        ).strftime("%Y/%m")
        missing_quarters = sorted(set(expected_periods) - holdings_periods)
    else:
        missing_quarters = []
    report.extend(
        [
            md_table(["檔案", "資料大小", "日期資訊", "報酬欄位", "持股／權重欄位", "持股快照檢查"], etf_rows),
            "",
            (
                f"- 0056 日價資料：{sum(len(frame) for frame in etf_price_frames):,} 列，"
                f"{etf_price_dates.min().date()} ～ {etf_price_dates.max().date()}；具收盤價與日報酬率欄，"
                "但欄位定義未能證明日報酬是含息總報酬。"
                if not etf_price_dates.empty
                else "- 0056 日價資料：未辨識到同時含日期、收盤價、報酬率欄的資料。"
            ),
            (
                f"- 0056 現金股息資料：{len(etf_dividend_dates)} 筆可解析事件日期，"
                f"{etf_dividend_dates.min().date()} ～ {etf_dividend_dates.max().date()}；「年月日」的事件意義待確認。"
                if not etf_dividend_dates.empty
                else "- 0056 現金股息資料：未辨識到日期＋現金股息欄。"
            ),
            (
                f"- 持股快照：{len(ordered_periods)} 個季度月份，{ordered_periods[0]} ～ {ordered_periods[-1]}；"
                f"區間內缺少的季度月份：{', '.join(missing_quarters) if missing_quarters else '無'}。"
                if ordered_periods
                else "- 持股快照：未辨識到年月、標的碼與投資比率％欄。"
            ),
            (
                f"- 「投資比率％」各快照合計範圍為 {min(holdings_weight_sums):.2f}%～"
                f"{max(holdings_weight_sums):.2f}%；未呈現為約 100% 的組合權重，"
                "須確認欄位分母／意義，不能直接當作投資組合權重。"
                if holdings_weight_sums
                else "- 無法檢查各快照投資比率合計。"
            ),
            f"- 可作為報酬／ETF 價格候選資料的檔案：{', '.join(etf_return_evidence) if etf_return_evidence else '未辨識'}。",
            f"- 含持股／權重欄或日期矩陣的候選檔案：{', '.join(etf_holdings_evidence) if etf_holdings_evidence else '未辨識'}。",
            "- 每季快照只表示該年月的匯出持股，不代表該組合在該月何時公告、何時生效；須確認快照日期與指數／ETF 再平衡生效規則，避免以期末持股回填期初。",
            "",
        ]
    )

    # Determine whether the equity price files themselves include the ETF symbol for each year.
    price_etf_rows = []
    for category in sorted(PRICE_FOLDERS):
        for path in sorted(path for path in loaded if folder_category(path) == category):
            frame = loaded[path]["frame"]
            cols = loaded[path]["columns"]
            code_col = col_match(cols, r"^(代號|股票代號|證券代號|股票代碼)$")
            date_col = col_match(cols, r"^(年月日|年月|日期|交易日)$")
            if code_col:
                etf_frame = frame[frame[code_col].astype("string").str.strip().eq("0056")]
                start, end, valid, _ = date_summary(etf_frame, date_col)
                price_etf_rows.append([category, path.name, len(etf_frame), f"{start} ～ {end}" if valid else "無 0056 日期列"])
    report.extend(
        [
            "### 價格檔中是否含 0056 代號",
            "",
            md_table(["價格類別", "年度檔", "0056 資料列", "日期範圍"], price_etf_rows) if price_etf_rows else "沒有可用的代號欄可檢查。",
            "",
        ]
    )

    report.extend(
        [
            "## 8. 是否足以回測 2017～2026 複製策略",
            "",
            "### 判斷：可作為回測資料底稿，但目前不足以直接進行可信的 2017～2026 複製策略回測。",
            "",
            "最低必要條件及本次資料檢查結果：",
            "",
            f"- **成分股及權重的歷史快照**：實際找到 {len(ordered_periods)} 個季度持股月份（{ordered_periods[0] if ordered_periods else '—'}～{ordered_periods[-1] if ordered_periods else '—'}），可支援季度層級研究；但投資比率合計不是約 100%，且快照公告／生效時點未確認，不能直接當成可交易權重。",
            "- **PIT 可得時點**：股利資料中需確認公告日期／時間與事件語意；若缺歷史可得時間，回測可能使用尚未公開的資料。",
            "- **報酬口徑一致**：明確選擇調整價總報酬或未調整價加現金股利；不得重複計入股息。調整因子是否包含現金股利、稅費尚待欄位定義確認。",
            f"- **0056 基準歷史**：已找到 0056 日價及日報酬率資料，範圍 {etf_price_dates.min().date() if not etf_price_dates.empty else '—'}～{etf_price_dates.max().date() if not etf_price_dates.empty else '—'}；但尚未確認日報酬是否含息總報酬。2026 僅至目前資料日，非完整年度。",
            "- **交易假設**：目前檢查範圍未見交易成本、稅、滑價或執行時點定義；這些是回測所需假設，不應以空值代替。",
            "",
            "本次依照要求只做資料檢查，沒有執行策略回測，也沒有填補任何缺失值。",
            "",
            "## 附註",
            "",
            "- 日期解析接受常見 `YYYYMMDD` 和日期字串；非空但解析失敗數量列於表格。原始格式未做修改。",
            "- 程式只掃描 `CSV_Output/` 作為 TEJ 匯出資料；工作區 `.venv/` 中 30 個第三方套件測試 CSV 已辨識但排除。",
            "- 單位／欄位語意中未能由欄名直接判定者標示「待確認」，應以 TEJ 原始欄位字典、匯出設定或資料供應方說明核實。",
            "",
        ]
    )

    REPORT_PATH.write_text("\n".join(report), encoding="utf-8")
    print(f"資料檔：{len(files)}；成功讀取：{len(loaded)}；讀取失敗：{len(errors)}")
    print(f"報告：{REPORT_PATH}")


if __name__ == "__main__":
    main()
