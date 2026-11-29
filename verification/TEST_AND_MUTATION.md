# 測試與 Mutation Test 紀錄

## 自動化測試範圍

以標準函式庫 `unittest` 執行：

```powershell
python -m unittest discover -s tests -v
```

測試涵蓋 PIT 嚴格時點、未來日期不入選、歷史股票池與前 150 大、股利缺失不可當零、最高殖利率及權重、持倉自然漂移、訊號／成交日分離、下個交易日成交、零成交與停牌缺列、交易成本從 NAV 扣除、單邊／總換手率定義，以及未確認的 0056 比較欄位必須顯示「待確認」。

## Mutation Test 執行程序

1. 在 `app/signal_dividend_yield.py` 暫時把殖利率排序由高到低改成低到高。
2. 只執行 `test_highest_yield_is_ranked_first`，預期測試失敗；若通過則代表排名測試未保護策略規則。
3. 還原排序方向。
4. 執行完整測試集，全部通過後才重新執行 `python -m app.run_backtest`。

實際 mutation 失敗輸出與還原後完整測試結果記錄於本文件。Mutation 不得留在正式程式碼。

## 本次實際執行結果

- Mutation 負向控制：**預期失敗**；錯誤的低到高排序把 `1101`（較低殖利率）排在 `1102` 前，`test_highest_yield_is_ranked_first` 失敗。
- 還原排序後：`python -m unittest discover -s tests -v` **14 項通過**；`python -m compileall -q app tests` 通過。
- `python -m app.run_backtest` 已在本機 TEJ 資料存在時執行四個策略版本；由於授權公開範圍未確認，數值、逐筆結果及圖表均留在 Git 忽略的 `results/`，不在本文件複製。
- 報酬口徑閘門未開啟時，正式 0056 比較的報酬差、每日追蹤誤差及年化追蹤誤差都保持「待確認」。每日追蹤誤差定義為對齊日報酬差的樣本標準差；年化另乘 `sqrt(252)`。
- `.gitignore` 的原始匯出、處理資料、結果資料及安全測試 CSV 規則以臨時 Git 工作目錄 `check-ignore` 驗證；目前工作區本身沒有 Git repository。

## 交易成本與權重核對

- 調倉前 NAV 減調倉後 NAV 必須等於手續費、賣出交易稅與滑價總和。
- 買入、賣出名目金額按調倉前 NAV 計算；單邊換手率定義為買賣合計的 1/2，買賣合計換手率另列。
- 非調倉日只按已持有資產的價格變動更新權重，不重新套用目標權重。
- 成交日期晚於訊號日期；成交日缺列、零成交量或無正收盤價時不假設成交。

## 已知尚未可由單元測試消除的風險

TEJ Pro 調整因子及含息報酬定義、歷史 PIT 修訂時間、下市補償價、普通股歷史主檔與真實成交滑價尚需人工資料／欄位確認。這些不確定性使實際報告維持探索性標記。
