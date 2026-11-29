# GitHub 上傳前專案整理與最終驗收

- **檢查日期：** 2026-11-29
- **工作區：** `Tejpro`
- **檢查結論：** 自動化測試可執行；資料路徑忽略規則已用隔離的暫存 Git 工作目錄驗證。**目前工作區不是 Git repository，不能確認分支、追蹤索引、提交歷史、遠端或 GitHub 上已有的檔案；暫不核准 commit／PR。**
- **策略狀態：** V1 固定 50 檔仍是主要 Baseline；本次沒有改變選股、權重、調倉或成交策略。0056 正式含息績效、報酬差及追蹤誤差仍待來源口徑確認。

## A. 專案整理摘要

### 應用程式整理

將根目錄執行程式移至課程指定的 `app/`，並讓資料根路徑仍指向專案根目錄：

| 原位置 | 整理後位置 | 路徑／使用方式 |
|---|---|---|
| `convert_csv.py` | `app/convert_csv.py` | 根路徑使用 `Path(__file__).resolve().parents[1]` |
| `inspect_csv_data.py` | `app/inspect_csv_data.py` | 同上；輸出檢查報告到專案根目錄 |
| `prepare_data.py` | `app/prepare_data.py` | 同上；仍讀取 `CSV_Output/`、寫入 `processed/` |
| `run_backtest.py` | `app/run_backtest.py` | 同上；統一以 `python -m app.run_backtest` 執行 |

搬移後已確認檢查及前處理模組解析到目前專案根目錄，並由 `python -m app.run_backtest` 完成四版本全資料回測。沒有建立重複的根目錄 wrapper。

### 文件、設定及檢查

- 修改 `app/benchmark.py`、`app/report.py` 與 `tests/test_benchmark.py`，分列每日追蹤誤差和年化追蹤誤差；`app/backtest.py`、選股公式及策略設定未更動。
- 更新 `.gitignore`、`requirements.txt`、`README.md` 及 `verification/TEST_AND_MUTATION.md`。
- 新增 `AGENTS.md`，列明 User Story 驅動、PIT、成本、測試、資料保護及 MVP 不做機器學習等規範。
- 擴寫 `README.md`，說明研究目的、策略、版本、環境、實際 module 指令、資料限制及官方規則連結待補狀態。
- 新增 `docs/USER_STORIES.md`、`docs/ADR.md`、`docs/PIT_ALIGNMENT.md`、`docs/PROPOSAL.md`。
- 新增 `features/replication.feature`；對應目前 unittest。尚無 Behave step definitions，故 Gherkin 檔是驗收規格，不宣稱可直接用 Behave 執行。
- 新增不含 TEJ 明細及個人反思的 `ai_log/AI協作日誌.md`；保留組員自行撰寫個人心得的空間。
- 新增本檔 `verification/GITHUB_PRE_UPLOAD_CHECK.md`。
- 擴大 `.gitignore` 以排除原始匯出、處理資料、所有結果、壓縮檔、虛擬環境、機密與本機資料檢查報告；移除通用 `*.csv` 忽略，讓經檢查的合成測試 CSV 可以被納入。
- `requirements.txt` 依程式直接使用的第三方套件列出 pandas、NumPy、openpyxl、matplotlib，未加入 Behave 或策略無關套件。
- 正式比較表增加每日追蹤誤差及年化追蹤誤差欄位。每日值為對齊日報酬差的樣本標準差；年化值另乘 `sqrt(252)`。口徑未核實時兩欄仍為「待確認」。

### 保留與未解事項

- **保留：** V1/V2、V1_Jul2018/V2_Jul2018 及現有資料處理流程；本次未更動策略規則。
- **尚未解決：** TEJ 欄位定義與衍生結果公開授權；0056 含息報酬、個股調整價股利口徑及 PIT 歷史可得時間；正式官方指數規則來源連結；第一週 MVP 原始規格；正確 Git clone 的追蹤／提交狀態。
- 因工作區沒有 `.git`，任何搬移在該目錄都無法由 Git diff 歷史還原；組員需在正確 clone 中對照以下候選檔與原分支後再採用。

## B. GitHub 上傳檢查表

| 檢查項目 | 狀態 | 實際證據 | 修正結果 | 待辦事項 |
|---|---|---|---|---|
| 應用程式位於 `app/` | PASS | 根目錄不再有 Python 執行程式；四支入口已搬移 | 已更新模組資料根路徑與 README module 命令 | 在正確 Git clone 比對組員原有變更 |
| User Story 與課程規範 | PASS | `docs/USER_STORIES.md`、`AGENTS.md` | 加入 PIT、歷史股票池、成本及驗收依據 | 組員確認與課程原始 handout 一致 |
| Gherkin 與測試對應 | PARTIAL | `features/replication.feature` 對應 3 項 unittest 情境 | 已涵蓋 PIT、歷史股票池、訊號／成交分離 | 沒有 Behave step definitions；若課程要求可執行 Gherkin，需補 runner/steps |
| ADR 與 PIT 文件 | PASS | `docs/ADR.md` 8 項決策；`docs/PIT_ALIGNMENT.md` 有期間、日期、缺值處理 | 納入替代方案、理由及代價 | TEJ 公告欄位語意待人工確認 |
| 一頁改善提案 | PARTIAL | `docs/PROPOSAL.md` 含方向、對照、資料、風險及第 3–8 週時程 | 方向二第一志願、方向一備案均標示暫定 | 組員須確認方向；正式 PDF 仍依 iLearn 另交 |
| 官方指數規則來源 | NEED_CONFIRMATION | 工作區沒有已核實官方連結 | README 與提案未捏造網址，標示待補 | 組員從官方發行人／指數機構來源核實後補上 |
| 主要策略 Baseline | PASS | `features/backtest_config.json` 的 V1 為全期間 50 檔；兩個口徑旗標皆為 `false` | 保留 V1 為主要 Baseline；沒有依績效改版 | 無 |
| 真實 0056 正式比較 | NEED_CONFIRMATION | 口徑旗標為 `false`；比較表報酬、每日及年化追蹤誤差均標待確認 | 未宣稱真實含息績效或策略優於 0056 | TEJ Pro 人工核實含息與調整口徑後才可啟用 |
| 依賴與 Python 環境 | PASS | Python 3.11.15；直接依賴見 `requirements.txt`；匯入、測試及回測成功 | 無本機絕對路徑依賴 | 其他 Python 3.10+ 平台尚未交叉測試 |
| 轉檔／檢查／前處理入口 | PARTIAL | 檔案搬移後檢查及前處理模組根路徑可解析；完整步驟以前產生的本機資料仍存在 | README 指令已改成 `python -m app.*` | 為避免重寫既有處理資料，搬移後未重跑轉檔、檢查、前處理全資料流程；需在資料副本驗證 |
| 密碼、金鑰及個人路徑掃描 | PASS | 對候選程式／文件搜尋常見金鑰及密碼格式無命中；未找到本機絕對使用者路徑 | `.gitignore` 加入 `.env`、credentials、secrets、key/pem 忽略 | 這是模式掃描，不取代正式 secret scanner |
| TEJ 路徑忽略規則 | PARTIAL | 暫存 Git repo 的 `git check-ignore` 證實原始匯出、`processed/`、`results/` 等會被忽略；合成測試 CSV 未被忽略 | `.gitignore` 依資料路徑排除，不再無差別忽略所有 CSV | 工作區本身無 Git，尚未驗證實際 index |
| 原始與結果授權 | PARTIAL | 工作區有 40 份 TEJ Excel、3 個資料 ZIP、40 個轉換 CSV；`processed/` 含逐筆資料，`results/` 含持股、交易、NAV 及報告 | 上述路徑均排除上傳 | TEJ 授權及衍生結果公開權仍需人工確認 |
| Git 分支、index、remote 及歷史 | NEED_CONFIRMATION | `git status`、`git ls-files`、`git log`、branch/remote 查詢均因無 `.git` 無法讀取 | 沒有提交、推送、初始化或改寫歷史 | 在正確 clone 重做完整唯讀檢查 |
| 第一週 MVP 與組員成果 | NEED_CONFIRMATION | 沒有第一週 MVP 規格或組員原始 Git branch 可供比對 | 未刪除任何本機資料檔；本次只搬移入口和增補文件 | 由組員在課程原 repo 核對必要 MVP 功能及變更歸屬 |

## C. 可上傳候選檔案

以下是**可供正確 repository 核對後選擇加入**的程式、通用文件與合成測試；不是已確認的 Git index，也尚未在實際 Git clone 中檢查。

- 根目錄：`.gitignore`、`AGENTS.md`、`README.md`、`requirements.txt`。
- `app/`：`__init__.py`、`backtest.py`、`benchmark.py`、`convert_csv.py`、`data_loader.py`、`inspect_csv_data.py`、`prepare_data.py`、`report.py`、`run_backtest.py`、`signal_dividend_yield.py`、`universe_builder.py`。
- `tests/`：`test_backtest.py`、`test_benchmark.py`、`test_signals.py`。目前測試資料在程式內合成產生，沒有另存的合成 CSV fixture。
- `features/`：`backtest_config.json`、`replication.feature`。
- `docs/`：`ADR.md`、`PIT_ALIGNMENT.md`、`PROPOSAL.md`、`USER_STORIES.md`。
- `ai_log/`：`AI協作日誌.md`。
- `verification/`：`TEST_AND_MUTATION.md`、本驗收報告 `GITHUB_PRE_UPLOAD_CHECK.md`。

程式包含 TEJ 匯出欄位映射名稱，但不含 TEJ 資料列。公開前仍需確認組員對程式及欄位映射的分享權限。**目前沒有任何 `results/` 檔案列為已確認可公開。**

## D. 不可上傳／待授權確認檔案

### 實際存在的授權資料與結果

- `DataExport(已調整股價)/`、`DataExport(未調整股價)/`、`DataExport(現金股利)/`、`0056DataExport/`：40 份 TEJ Excel 匯出。
- 上述來源目錄內 3 個 ZIP：調整價、未調整價、現金股利來源壓縮檔。
- `CSV_Output/`：40 份 TEJ 轉換 CSV。
- `processed/`：`prices.csv`、`dividends.csv`、`benchmark.csv`、`holdings.csv` 及含資料明細的前處理報告。
- `results/`：每日 NAV、調倉及交易明細、持股、季度重疊、績效摘要與圖表；可能包含或可還原 TEJ 衍生資料。
- `.venv/`、`__pycache__/`：本機環境及快取。
- `TEJ_DATA_CHECK.md`、`verification/TEJ_PRO_MANUAL_CHECKLIST.md`、`verification/AI協作日誌.md`：含來源欄位或 TEJ 衍生紀錄；授權未確認前保持本機。
- `data/raw/`、`data/processed/`：目前不存在，但已加入忽略規則。

### 機密檢查

- 在候選程式與文件中搜尋常見 token、private key、API key、password 格式，未發現實際憑證命中。
- 根目錄盤點未見 `.env`；使用者仍應在實際 Git clone 中檢查未列出的隱藏檔及個人新增檔案。
- `.gitignore` 無法移除已追蹤資料，也無法抹除歷史提交；目前因沒有 Git metadata，**不能確認以上路徑是否曾被提交至遠端**。

## E. 測試證據

| 驗證 | 指令／方法 | 實際結果 |
|---|---|---|
| 自動化測試 | `python -m unittest discover -s tests -v` | 14 項通過、0 項失敗 |
| Mutation Test | 暫時把殖利率排序改為低到高，再執行最高殖利率測試 | 如預期失敗；錯誤版本選出合成測試中的 1101 而非 1102；已還原 |
| 還原後測試 | 再執行上述完整 unittest | 14 項通過 |
| 語法編譯 | `python -m compileall -q app tests` | 通過 |
| 搬移路徑 | 匯入 `app.prepare_data`、`app.inspect_csv_data` 並比較專案根目錄 | 根路徑解析符合預期 |
| 回測入口 | `python -m app.run_backtest` | 搬移後實際執行成功，四版本皆產生本機結果；其數值及檔案不列入公開候選 |
| 無 TEJ 的驗收 | 單元測試使用程式內合成 DataFrame | 可單獨執行，不要求 TEJ 檔案；不代表真實績效 |
| 資料轉換／檢查／前處理入口 | 執行前曾以原根目錄入口處理本機資料；搬移後檢查／前處理模組根路徑已確認 | 轉換、檢查與前處理命令搬移後未全部重跑；不在本驗收中宣稱全管線已由新 module 命令重新驗證 |
| 忽略規則 | 暫存空 Git repo 執行 `git check-ignore --no-index` | 授權資料與結果路徑被忽略；`tests/fixtures/synthetic_prices.csv`、程式碼及文件不被忽略 |

已知資料限制、交易假設及研究數字詳見本機 `results/BACKTEST_REPORT.md`；該報告不在公開候選清單。

## F. Git 狀態與建議指令

### 實際 Git 狀態

| 項目 | 結果 |
|---|---|
| 是否位於 Git repository | 否；工作區根目錄沒有 `.git`，`git rev-parse --show-toplevel` 回報不是 repository |
| `git status --short --branch` | 無法執行：不是 Git repository |
| `git ls-files` | 無法讀取追蹤清單 |
| `git status --ignored --short` | 無法讀取實際 ignored／tracked 狀態 |
| `git diff --stat`／`git diff --cached --stat` | 沒有 repository/index 可比較 |
| `git log --all --stat` | 無本機提交歷史可檢查 |
| branch、remote、未提交修改、衝突 | 均未知；不得推定為空或乾淨 |
| 已追蹤／歷史授權資料 | 未能檢查；屬於上傳前重大阻塞 |

已使用隔離的臨時 Git 工作目錄驗證 `.gitignore` 匹配行為；這不能代替正確 clone 的 `git check-ignore`、index 或歷史稽核。

### 建議的後續 Git 操作順序（尚未執行）

1. 由組員提供或開啟正確的 GitHub repository clone；**不要在目前資料工作區直接 `git init`**。
2. 先執行 `git status --short --branch`、`git remote -v`、`git branch -a`、`git ls-files`、`git status --ignored --short`、`git diff --stat`、`git diff --cached --stat`、`git log --all --stat`。
3. 針對 TEJ 原始目錄、`processed/`、`results/`、ZIP、環境及授權報告執行 `git check-ignore -v <path>`；另查 `git ls-files` 與 `git log --all -- <敏感路徑>`。
4. 若任何授權資料曾被追蹤或提交，先停止上傳並由組員／資料授權負責人處理；不要在本次操作中重寫歷史或強制推送。
5. 逐項核准 C 節候選清單後才可明確列檔 `git add <approved paths>`，不可使用 `git add .`；檢查 `git diff --cached --stat`、`git diff --cached --check`、`git status`，再由使用者決定是否 commit。
6. 建議 commit message：`feat: complete week 3 ETF replication and MVP improvements`。
7. 核准後在第三週作業分支 push，建立 PR 回 `main`；建議 PR 標題：`Week 3 - 0056 ETF Replication and MVP Improvements`。

建議 PR 說明草稿（只在正確 clone、逐檔核准及資料歷史檢查後使用）：

```markdown
## 內容
- 整理 TEJ 資料檢查／前處理入口及第三週 Baseline 研究文件。
- 保留 V1 固定 50 檔主要 Baseline、V2 與兩個 2018-07 敏感度版本；四版本探索回測輸出因授權未確認不隨 PR 提交。
- 補上 PIT、交易成本、訊號／成交分離驗收與測試。
- 加入 User Story、ADR、PIT 對齊表、暫定 ETF 改善提案及 AI 協作紀錄。
- MVP 結構修正是把程式入口移至 `app/` 並調整根路徑；第一週功能規格未提供，不宣稱其他 MVP 功能已修正。
- 加強 `.gitignore`，不提交 TEJ 原始、處理、持股、交易、NAV、績效或圖表資料。

## 驗證
- `python -m unittest discover -s tests -v`：14 項通過。
- 殖利率排序反轉 Mutation Test 如預期失敗，程式已還原。
- `python -m compileall -q app tests` 通過。

## 限制
- TEJ 授權與衍生結果公開範圍待人工確認；真實績效輸出留在本機。
- 0056 含息報酬、個股調整價股利口徑及 PIT 可得日期尚未確認；正式差異表保持待確認。
- 官方指數規則連結、第一週 MVP 規格與組員研究方向待確認。
```

本次未建立分支、未 `git add`、未 commit、未 push、未建立 PR、未合併 main。

## G. 最終判斷

1. **專案是否符合 GitHub 上傳資料安全要求？** `.gitignore` 對目前已知授權路徑及結果的規則經隔離測試有效，並保留合成 CSV；但因沒有 Git repository，無法檢查實際 index、遠端或歷史。**目前只能判定規則部分符合，不能核發 GitHub 安全上傳通過。**
2. **專案是否能執行自動化驗收？** 可以。Python 3.11.15 下 14 項 unittest 通過、`compileall` 通過；測試採合成資料，無需 TEJ 輸入。
3. **是否符合老師 MVP 與第三週要求？** 本次使用者列明的 V1/V2、PIT、成本、四版本探索回測及資料限制均保留並整理；但沒有第一週 MVP 原始規格或教師 handout 可比對，且 Gherkin 尚無 Behave runner。整體課程符合度為**部分確認**，不可宣稱所有課程要求均已驗收。
4. **仍需人工確認？** 正確 Git clone／branch／remote／提交歷史；有無曾提交 TEJ 資料；TEJ 原始及衍生結果分享權；0056 含息與個股調整價定義；PIT 歷史可得時間；官方指數編製規則連結；第一週 MVP 規格；第四組研究改善方向。
5. **是否可以開始 Commit 及 PR？** **目前不可以。** 先取得正確 clone，完成歷史／追蹤資料掃描並由組員核准候選檔；資料若曾出現在歷史提交，按授權流程處理後再決定是否開始 PR。此項與本機程式測試通過是兩個不同判斷。

## H. 上傳作業追加紀錄（2026-11-29）

以下狀態更新原始檢查時的「目前不是 Git repository」結論；原檢查紀錄仍保留作為上傳前狀態證據。

- 使用者確認此專案尚未上傳過 GitHub，並選擇建立 **Private** repository。
- GitHub 上已建立空 repository：`https://github.com/D1223719/tejprofinal_12`。
- 本機已初始化 `main` 分支，並明確 stage 27 個程式、測試、課程文件及安全驗收檔；未使用 `git add .`。
- stage 清單不含 TEJ Excel/CSV/ZIP、`processed/`、`results/`、虛擬環境、`TEJ_DATA_CHECK.md`、TEJ Pro 欄位檢查清單或本機 TEJ 協作紀錄。`git check-ignore` 已在此 repository 對這些路徑逐一驗證。
- 本次執行 `python -m unittest discover -s tests -v`：14 項通過；`python -m compileall -q app tests` 通過；`git diff --cached --check` 通過。
- 建立 repository 不等於確認 TEJ 授權或正式績效口徑；遠端只準備接收上列程式及一般文件，不含 `results/` 中的績效與明細。
