# CodeCards v6.1.0 SQL 路徑驗證

2027-01-01 · [PR #1](https://github.com/weizhe0422/codecards/pull/1) · [前一輪紀錄](SQL-PATHS-VALIDATION.md) · [逐案結果](validation/sql61/paths.json)

## 六個合併前必測案例

以下六個案例在 9012601 都能重現，在 6.1 全部符合預期。原始輸入與六個對照組放在 [check_paths61.py](tools/check_paths61.py)。[test_sql61.py](Layer1/test_sql61.py) 在安裝版自測和 CI 也會執行。測試比較該出現和不該出現的資料表，另檢查讀寫方向、QUERY 與執行行號。測試只解析合成原始碼，不執行 Delphi 或連線到 Oracle。

| 案例 | 輸入 | 預期結果 |
|---|---|---|
| 1 | Delphi 把 `flags := []` 傳給 StringReplace | 只替換第一次，得到 WIP_A、LOT_B，排除 WIP_B |
| 2 | PL/SQL 除數是變數，ZERO_DIVIDE 執行動態 SQL | 只刪除 AUDIT_ZERO |
| 3 | PL/SQL 未知輸入指定給 VARCHAR2(2)，VALUE_ERROR 執行動態 SQL | 只刪除 AUDIT_LEN |
| 4 | Delphi 的 div 可能拋錯，except 開啟查詢 | 只讀取 AUDIT_ZERO |
| 5 | DBMS_SQL.PARSE 全部用具名參數 | 只讀取 EQP_X |
| 6 | 把 statement 移到第一個具名參數 | 只讀取 EQP_X |

也測試位置與具名混用、無法求值的 statement、旗標轉存及變更、大小寫、未知旗標、已知非零整數除數、巢狀長度宣告與已知字串超長。輸入不明時保留未解析訊號。長度模型僅涵蓋可辨識的區域文字宣告。已知值按字元或 UTF-8 位元組估計，未知寬度的指派在明確處理 VALUE_ERROR 時列入。執行期 NLS 設定、隱式轉型、完整的例外型別分派和條件可達性仍需檢查。靜態關聯不能證明發生過實際讀寫。

## 固定輸入及隨機程式

相同的 765 組輸入分別使用四版引擎。逐案差異見 [fixed.csv](validation/sql61/fixed.csv)，負號表示少表，正號表示多表，sql/method 表示 SQL 或執行方法不同。duplicate 是依整組檔案內容的 SHA-256 標示，去重時保留首次出現者。676 組明列資料表集合。漏表、多表以案例計算，兩者可能重疊。OPENED 比對 SQL 和方法，其餘依測試定義比對 SQL，另有專項測試檢查位置和狀態。

| 被測引擎 | 差異 / 765 | 漏表 / 多表 | 去重差異 / 758 | 去重漏表 / 多表 |
|---|---:|---:|---:|---:|
| 462cf632a2c359a6e449d3d5e35311a5a7db7d32 | 637 | 300 / 146 | 630 | 296 / 146 |
| 961cfbde13cee2c2042723e365504e9d2b083ca3 | 142 | 93 / 48 | 140 | 91 / 48 |
| 901260138b75b09ebc4a481ad24cebde150a57f2 | 0 | 0 / 0 | 0 | 0 / 0 |
| v6.1.0 | 0 | 0 / 0 | 0 | 0 / 0 |

這六個反例原本在 765 組之外，兩套測試各自計數。三語言 57 個展示案例也分開驗證。不可相加換算召回率。

[隨機測試](validation/sql61/random.json) 在 Linux x86-64、Python 3.13.5、預設 120 輪產生 1,440 支程式。其中 687 支進入比對並通過，633 支經篩選未完成比對，另有 120 支檢查遞迴終止與缺口。633 支中 627 支來自單行變更類。另有 2,400 組字串函式。生成方式與種子見 [test_sql_random.py](Layer1/test_sql_random.py)。

## 混合版本與重跑

舊版讀取器驗證四份原生輸出時，只接受一般 procedure。6.1 對普通卡片沿用 1.1.0，對 trigger、view、component 輸出 1.2.0，並讀取舊的 1.0.0、1.1.0 及 PR 預覽輸出。四份相容匯出均經 v6.0.0 讀取器驗證，保留卡片 UID 與關聯。相容檔會替換三個種類，詳見 [操作指南](GUIDE.md#從程式碼追到欄位與規則)。先升級匯入端，再重新建卡或重新索引。既有團隊索引鍵改為 6.1.0/5。

從 6.1 原始碼根目錄執行。舊版目錄使用 v6.0.0 的原始碼或解壓後的正式 Ubuntu ZIP。跨版對照把 count_fixed.py 的第二個路徑換成舊引擎，移除 --gate 即可取得逐案差異。只載入可信任的引擎。

```sh
python3 -IB tools/check_paths61.py . --old-reader ../v6.0.0 > paths.json
python3 -IB tools/count_fixed.py . . --gate > fixed.json
CODECARDS_RANDOM=120 python3 -IB tools/count_random.py . > random.json
python3 -IB tools/test_sql_corpus.py
(cd Layer1 && python3 -EsB -m unittest test_sql61 test_sql_paths test_sql_random test_form_sql test_legacy_sql)
```

## 公開專案的量測範圍

[固定清單](examples/sql-corpus.json) 使用 HeidiSQL 與四個 PL/SQL 專案的完整 Git 提交。這是新樣本。舊紀錄缺少原始 76 個 Delphi 與 4 個 PL/SQL 的完整版本清單，額外的突變及破壞測試也缺少原始輸入。那些歷史數字不列為 6.1 驗收成果。請參閱[逐專案結果與執行環境](validation/sql61/README.md)。

把本機 Git 儲存庫依 owner/repo 放入 mirrors，可用 bare repo。工具僅讀指定 SHA 的 Git 物件，忽略工作樹、symlink 與子模組。每個專案一個程序，使用內建解析器、預設副檔名、cp950 備援編碼，不啟用前處理、額外元件、規則、模型或資料庫。設定檔沿用引擎的選取規則。只輸出彙總，不寫出來源或 SQL 原文。

```sh
python3 -IB tools/sql_corpus.py examples/sql-corpus.json ../mirrors --engine . > public.json
python3 -IB tools/sql_corpus.py examples/sql-corpus.json ../mirrors --engine ../v6.0.0 > previous.json
```

locations 按專案、檔案、行號計算，queries 計 QUERY 節點，status 分列解析狀態。edges 包含所有關聯。distinct_data_links 按來源卡、操作、目標資料卡去重。inputs 是入選原始檔清單摘要，unreadable 是無法解碼的檔案數。時間涵蓋建卡，peak_mib 是程序記憶體高峰。只有人工逐案標記的資料才能用來評估找表準確率。

## 離線重建

先把 6.0.0 的兩個正式 ZIP 放在 ../previous，再從乾淨的 6.1 原始碼目錄執行。腳本先比對兩個已知摘要，再取回未變更的 Roslyn、Ubuntu 執行環境與模型。為得到相同壓縮結果，建置使用該 Ubuntu runtime 的 Python。Mac 及 Ubuntu 的執行環境條件見操作指南。

```sh
python3 -IB tools/prepare_vendor61.py ../previous
mkdir -p ../build-rt
tar -xzf vendor/runtime.tar.gz -C ../build-rt
../build-rt/bin/python3 -IB tools/build.py
python3 -IB tools/sync_ubuntu.py dist/CodeCards-6.1.0-Ubuntu.zip
python3 -IB tools/check_packages6.py
python3 -IB tools/check_release.py
```
