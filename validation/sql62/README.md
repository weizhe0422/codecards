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

Linux x86-64 上的安裝版跑完 359 項測試，包含 SQL、團隊工作區、混合語言與批次處理。另確認刻意修改分卷會被拒絕。最後一輪僅調整大盤篩選以排除非 QUERY 的候選節點，重建兩版安裝檔，另驗證瀏覽器、安裝檔摘要、6.1.0 升級至 6.2.0、回復及設定檔雜湊。

[跨平台驗證](https://github.com/weizhe0422/codecards/actions/runs/53132813667)使用 GitHub Actions 重建兩個安裝包，逐一比對 SHA-256，並在 Chrome 檢查中英文官網。Ubuntu 22.04 與 24.04 的容器使用非特權帳號，停用對外網路，測試分卷與 ZIP 安裝、SQLite FTS5、Studio、本機示範建卡與回歸案例。macOS 15 使用 Apple Silicon，測試從 6.1.0 升級、切回舊版、重裝、設定保留及解析器重用。

[下載 v6.2.0](https://github.com/weizhe0422/codecards/releases/tag/v6.2.0) 後請核對 SHA256SUMS.txt。從原始碼安裝 Ubuntu 版可執行 `sh offline/install.sh`。舊快照保留原結果，請重新建卡或重新索引以啟用新統計。

## English summary

Across five pinned repositories, 865 files were examined and six could not be decoded. Unresolved QUERY paths fell from 3,100 to 2,968 across 1,409 source locations, down from 1,416. Distinct data links rose from 393 to 440. The new engine records 187 editor, export and regex strings as SQL_TEXT without assigning read or write links. These counts describe coverage. They do not measure accuracy. No LLM or live database was used.

The [platform checks](https://github.com/weizhe0422/codecards/actions/runs/53132813667) cover package hashes, both site languages, offline Ubuntu 22.04 and 24.04 containers, plus upgrade, rollback and reinstallation on macOS 15 arm64. See the [English guide](../../GUIDE.en.md) for installation and migration. Rebuild or reindex older snapshots for the SQL quality dashboard.
