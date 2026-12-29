# CodeCards Studio v6.0.0

[繁體中文操作指南](https://weizhe0422.github.io/codecards/guide.html#sql) · [English guide](https://weizhe0422.github.io/codecards/en/guide.html#sql) · [57 個互動範例](https://weizhe0422.github.io/codecards/#sql) · [永久回歸測試](https://github.com/weizhe0422/codecards/blob/v6.0.0/SQL-REGRESSION.md)

## 6.0 程式碼建卡

- Studio、Git 與批次沿用相同的程式卡、資料卡、錯誤卡及 SQL 分析。從團隊工作區的 Code → Card 或離線 Cards.html 開啟高階卡片與獨立稽核。
- 新增系統、功能、流程、規則、欄位、設定、介面等七類卡片，另附查詢、例外、交易和資料字典物件。結果寫入 Knowledge.json 與 SQLite。保留舊版快照，重新建卡才會出現新內容。
- C# 追蹤 if、switch 和條件運算式，Roslyn 跨檔繫結多載與繼承。未登錄的 SQL 參數另列待核對。支援同一方法內 Delphi SQL.Text、SQL.Add 與 Open 或 ExecSQL 配對。Delphi 已設定元件及 PL/SQL 共用 Oracle SQL 分析，支援可還原的 EXECUTE IMMEDIATE 與 DBMS_SQL.PARSE。
- 離線字典按範圍核對 schema、檢視表、同義詞和 DB Link。跨欄位推導、流程摘要與例外傳遞仍有靜態分析限制。詳見 GUIDE.md。
- 19 組查詢分別以 C#、Delphi 和 PL/SQL 驗證，共 57 個合成案例。另有分支、元件、字典、權限與跨入口測試。實際系統的準確率須另行量測。

## 延續的 C# SQL 功能

- Roslyn 靜態還原變數、常數、拼接、插值與 StringBuilder，追蹤可辨識的跨方法參數、回傳值和跨檔案呼叫。支援常見 OracleCommand、Dapper 和自訂 DAL。
- Oracle SQL 查詢樹辨識 CTE、別名、巢狀子查詢、逗號連接、引號、DB Link 和 MERGE 讀寫目標。動態表名、複雜分支和多載仍需人工核對。
- 卡片關聯、流程圖及團隊工作區提供原文搜尋。團隊查詢選「全部類別」。在「建卡品質」展開 C# SQL 覆蓋率，核對候選、解析缺口與來源。
- 19 案逐一核對 Studio 和團隊索引的完整讀寫集合。全部命中預期表名，18 案完整解析、1 案含執行期參數。此為合成回歸集，並未在企業 Oracle 資料庫執行。

## 升級前

停止服務並備份工作區。已有快照可沿用。重新索引 Git 分支，或重新建卡並匯入舊專案，才會建立全文索引和覆蓋率報告。若有 CODECARDS_ROSLYN 環境變數，請移除舊版覆寫或使用 5.1 工具。

**資料範圍變更**　結果 ZIP、離線 HTML 及團隊資料庫含已索引檔案的完整原始碼。所有工作區帳號都能搜尋。請依原始碼權限分享。Expert Agent 只提供核准卡片。

核對 SHA256SUMS.txt 後，Mac 使用 `python3 -I CodeCards-6.0.0-Mac.zip`。Mac 需要 Python 3.9+ 與 Git，首次在 Apple Silicon 編譯額外 Delphi 解析器需備妥 Xcode 命令列工具與 ARM64 FPC。Intel Mac 使用內建 Delphi 解析器。Mac 安裝包未經 Apple 公證。Ubuntu x86-64 解壓後使用 `sh install.sh`，也可從原始碼執行 `sh offline/install.sh`。支援 `--undo` 切回上一個程式版本，工作區資料請從備份還原。

## English

Version 6.0 adds a common card compiler, seven higher-level card types, a scoped offline Oracle catalog, a separate audit and 57 SQL regression examples. Reindex to generate Knowledge.json and browse relationships from the Code → Card tab. Studio reconstructs C# SQL, tracks calls across files, resolves Oracle query sources and write targets, and separates literal text matches from static relationships. The report shows coverage and unresolved paths. All 19 regression examples find the expected tables, including one candidate with a runtime parameter.

Back up the workspace before upgrading. Reindex or rebuild and import to enable source search. Result archives, offline viewers and team snapshots now include full indexed source files. All workspace members can search them. Restrict access accordingly.
