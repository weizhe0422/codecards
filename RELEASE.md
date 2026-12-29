# CodeCards Studio v5.1.0

[繁體中文操作指南](https://weizhe0422.github.io/codecards/guide.html#sql) · [English guide](https://weizhe0422.github.io/codecards/en/guide.html#sql) · [19 個互動範例](https://weizhe0422.github.io/codecards/#sql) · [永久回歸測試](https://github.com/weizhe0422/codecards/blob/v5.1.0/SQL-REGRESSION.md)

## 在 C# 找出 Oracle 資料表

- Roslyn 靜態還原變數、常數、拼接、插值與 StringBuilder，追蹤可辨識的跨方法參數、回傳值和跨檔案呼叫。支援常見 OracleCommand、Dapper 和自訂 DAL。
- Oracle SQL 查詢樹辨識 CTE、別名、巢狀子查詢、逗號連接、引號、DB Link 和 MERGE 讀寫目標。動態表名、複雜分支和多載仍需人工核對。
- 卡片關聯、流程圖及團隊工作區提供原文搜尋。團隊查詢選「全部類別」。在「建卡品質」展開 C# SQL 覆蓋率，核對候選、解析缺口與來源。
- 19 案逐一核對 Studio 和團隊索引的完整讀寫集合。全部命中預期表名，18 案完整解析、1 案含執行期參數。此為合成回歸集，並未在企業 Oracle 資料庫執行。

## 升級前

停止服務並備份工作區。已有快照可沿用。重新索引 Git 分支，或重新建卡並匯入舊專案，才會建立全文索引和覆蓋率報告。若有 CODECARDS_ROSLYN 環境變數，請移除舊版覆寫或使用 5.1 工具。

**資料範圍變更**　結果 ZIP、離線 HTML 及團隊資料庫含已索引檔案的完整原始碼。所有工作區帳號都能搜尋。請依原始碼權限分享。Expert Agent 只提供核准卡片。

核對 SHA256SUMS.txt 後，Mac 使用 `python3 -I CodeCards-5.1.0-Mac.zip`。Mac 需要 Python 3.9+ 與 Git，首次在 Apple Silicon 編譯額外 Delphi 解析器需備妥 Xcode 命令列工具與 ARM64 FPC。Intel Mac 使用內建 Delphi 解析器。Mac 安裝包未經 Apple 公證。Ubuntu x86-64 解壓後使用 `sh install.sh`，也可從原始碼執行 `sh offline/install.sh`。支援 `--undo` 切回上一個程式版本，工作區資料請從備份還原。

## English

Version 5.1 reconstructs C# SQL, tracks calls across files, resolves Oracle query sources and write targets, and separates literal text matches from static relationships. The report shows coverage and unresolved paths. All 19 regression examples find the expected tables, including one candidate with a runtime parameter.

Back up the workspace before upgrading. Reindex or rebuild and import to enable source search. Result archives, offline viewers and team snapshots now include full indexed source files. All workspace members can search them. Restrict access accordingly.
