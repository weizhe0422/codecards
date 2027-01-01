# CodeCards Studio v6.1.0

[繁體中文操作指南](https://weizhe0422.github.io/codecards/guide.html#knowledge) · [English guide](https://weizhe0422.github.io/codecards/en/guide.html#knowledge) · [驗證範圍](https://github.com/weizhe0422/codecards/blob/v6.1.0/SQL61-VALIDATION.md)

## 從資料表回到程式碼

- 相同方法的多次 SQL 執行保留各自位置，並呈現未解析分支。可從 Delphi 表單和方法追到資料表，未登錄元件仍標示為候選。
- Delphi 和 PL/SQL 的除零風險、PL/SQL 字串長度錯誤保留可能拋錯前的 SQL。Delphi StringReplace 追蹤旗標變數，Oracle DBMS_SQL.PARSE 支援具名、調序和混合參數。
- 新增 6 個永久反例，保留 57 個三語言範例，提供固定案例、隨機案例和公開專案的重跑工具。固定案例結果不代表實際系統召回率。

## 升級

先停止服務並備份工作區。先升級團隊工作區，再升級 Studio。重新索引 Git 分支，或重新建卡並匯入固定快照。既有快照保留原結果。含 trigger、view 或 component 的原生輸出採 1.2.0，請以 6.1 匯入。一般輸出沿用 1.1.0。僅供舊工具讀取的轉換方式見操作指南。自訂 Roslyn 需支援格式 60。

**資料範圍變更**　結果 ZIP、離線 HTML 及團隊資料庫含已索引檔案的完整原始碼。所有工作區帳號都能搜尋。請依原始碼權限分享。Expert Agent 只提供核准卡片。

核對 SHA256SUMS.txt 後，Mac 使用 `python3 -I CodeCards-6.1.0-Mac.zip`。Mac 需要 Python 3.9+ 與 Git，首次在 Apple Silicon 編譯額外 Delphi 解析器需備妥 Xcode 命令列工具與 ARM64 FPC。Intel Mac 使用內建 Delphi 解析器。Mac 安裝包未經 Apple 公證。Ubuntu x86-64 解壓後使用 `sh install.sh`，也可從原始碼執行 `sh offline/install.sh`。支援 `--undo` 切回上一個程式版本，工作區資料請從備份還原。

## English

Version 6.1 retains distinct SQL execution sites and unresolved paths. It tracks Delphi replacement flags, SQL at possible exception points and named Oracle DBMS_SQL.PARSE arguments. The six new counterexamples are permanent regressions. Static candidates still require review.

Back up the workspace, upgrade the team reader first and reindex Git branches or rebuild fixed snapshots. Jobs with triggers, views or components use contract 1.2.0. See the guide for an optional 6.0 card-only copy. Result archives and snapshots include indexed source code. Limit access accordingly. Verify SHA256SUMS.txt before installing. The Mac archive is not Apple-notarized.
