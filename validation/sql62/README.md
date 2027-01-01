# CodeCards 6.2.0 SQL 驗證

2027-01-01。基準為 v6.1.0 的提交 41ad4399fb3a3d6ea80c408c67ab446bfc6b46a7。五個專案的輸入摘要與該版相同。共 865 份檔案，其中 6 份無法解碼。使用內建解析器，未使用 LLM 或實際資料庫。

| 專案 | 未解析 QUERY 6.1 → 6.2 | 未解析位置 6.1 → 6.2 | 不重複資料關聯 6.1 → 6.2 |
|---|---:|---:|---:|
| HeidiSQL | 1,787 → 1,696 | 110 → 141 | 106 → 116 |
| Logger | 12 → 12 | 12 → 12 | 45 → 45 |
| alexandria-plsql-utils | 29 → 30 | 25 → 26 | 26 → 26 |
| utPLSQL | 1,264 → 1,222 | 1,261 → 1,222 | 131 → 167 |
| db-sample-schemas | 8 → 8 | 8 → 8 | 85 → 86 |
| 合計 | 3,100 → 2,968 | 1,416 → 1,409 | 393 → 440 |

## 解讀

- 3,390 筆 QUERY 中，208 筆已解析、214 筆候選、2,968 筆未解析。未解析按位置合併時仍可展開 1,559 條額外路徑。按專案、檔案、行號分組，同一行不同呼叫可能同組。
- 另有 187 筆 SQL_TEXT，涵蓋 139 筆編輯器、40 筆輸出和 8 筆正規表示式證據。舊版人工規則分類的 369 筆含同一位置推導的多種字串。新版先隔離各呼叫再列文字用途，兩者不能直接相減。
- HeidiSQL 有 411 筆出現在舊版沒列出的行，包含 338 筆 DDL、57 筆授權或撤銷及 16 筆 SHOW。另有 4 個既有位置恢復獨立指令。dbconnection.pas 的第 8408 行執行 SHOW EVENTS，舊版把先前的 SYSTEM.TABLES 查詢誤帶到這行。新結果仍保留第 8252 行的正確查詢。
- 36 筆 utPLSQL 由未解析轉成候選，變數仍保留在表名內。另有 4 筆原本已有其他關聯的查詢也有擁有者變數。6 筆時區型別誤判移除。Oracle 範例找回 DATABASE_SUMMARY，Alexandria 找回 XMLTABLE 並保留待確認狀態。
- 未解析用途含動態片段 1,427、DDL 845、DUAL 330、表函式 200、權限 80、其他指令 42、程式區塊 32、其他 12。DDL 和 DUAL 仍可能包含其他相依性。請查閱原始碼，不宜將分類視為正確率。

## 重跑

在完整原始碼根目錄執行下列指令。使用 [固定 Git 來源](../../examples/sql-corpus.json)，準備鏡像流程見 [6.1 基準](../sql61/README.md)。Roslyn 請使用已驗證的 CODECARDS_ROSLYN。互動測試需另備 Playwright 與 Chromium。

~~~sh
python3 -IB tools/sql_corpus.py examples/sql-corpus.json ../mirrors --engine . > public62.json
python3 -IB tools/count_fixed.py . . --gate > fixed62.json
python3 -IB tools/check_paths61.py . > paths62.json
(cd Layer1 && python3 -EsB -m unittest -v test_sql62 test_sql_audit61 test_sql61 test_sql_paths test_form_sql test_legacy_sql test_sql51 test_v6 test_sql_random)
python3 -IB tools/test_quality62.py --demo demo62.html
~~~

[五專案量測](v62.json) 保留引擎、輸入摘要和各用途統計。[差異](changes.json) 按專案與 QUERY ID 比對狀態，另依檔案、行號、操作和目標列出引用變化。SQL 字串變更可能產生新 ID。引用位置與方法層級關聯的分母不同。[固定案例](fixed.json) 共 765 組，758 組相異，其中 676 組明列資料表。[12 個對照案例](paths.json) 與 [158 項測試](regression.txt) 各自計算。

## 安裝與相容性

Linux x86-64 上的安裝版跑完 359 項測試，包含 SQL、團隊工作區、混合語言與批次處理。另確認刻意修改分卷會被拒絕。最後一輪僅調整大盤篩選以排除非 QUERY 的候選節點，重建兩版安裝檔，另驗證瀏覽器、安裝檔摘要、6.1.0 升級至 6.2.0、回復及設定檔雜湊。Mac 僅檢查雙架構執行檔、Roslyn、封裝及安裝邏輯，未實機安裝。

這是本機測試版本。下載連結與 Pages 預覽依發布後的網址產生，未上傳至 GitHub。直接使用隨附安裝檔，或在原始碼目錄執行 sh offline/install.sh 安裝 Ubuntu 版本。舊快照仍保留原結果，須重新建卡才會出現新統計。
