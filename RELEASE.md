# CodeCards Studio v6.2.0

[繁體中文操作指南](https://weizhe0422.github.io/codecards/guide.html#knowledge) · [English guide](https://weizhe0422.github.io/codecards/en/guide.html#knowledge) · [6.1 基準](https://github.com/weizhe0422/codecards/blob/v6.1.0/SQL61-VALIDATION.md)

## SQL 解析品質與用途

**SQL 解析品質**　開啟卡片關聯的「知識卡與建卡稽核」，或團隊工作區的 Code → Card。選擇「未解析位置」，按檔案與行號看哪些位置分支最多。點選一個位置展開各條路徑。上方指標顯示整份快照的資料，下方依用途和關鍵字篩選。要檢查編輯器、輸出或正規表示式的字串，選「僅文字證據」。這類 SQL_TEXT 不建立讀寫關聯，若後續執行，另在執行點建立 QUERY。

**候選判讀**　SQL*Plus 的 `&&owner..LOT_T` 和 `&owner..LOT_T` 會保留擁有者變數，不能據此判斷廠區。Delphi 的 `QuoteIdent` 僅在能辨識單一簡單名稱時還原為候選。查詢內的 DUAL、表函式與物件異動各有用途標示，仍保留原解析狀態。`Knowledge.json` 的 `summary.sqlQuality` 提供相同統計。重新建卡或重新索引後才有大盤。

修正 PL/SQL 的 AS 後首個變數名為 result、查詢內的 DEFAULT、時區宣告誤判。Delphi 將已知執行方法與分段組字串分開，依接收物件、方法、參數位置追蹤。已登錄的執行規則優先於顯示用途推斷。

## 升級

先停止服務並備份工作區。先升級團隊工作區，再升級 Studio。重新索引 Git 分支，或重新建卡並匯入固定快照。既有快照保留原結果。含 trigger、view 或 component 的原生輸出採 1.2.0，請以 6.1 以上版本匯入。一般輸出沿用 1.1.0。僅供舊工具讀取的轉換方式見操作指南。自訂 Roslyn 需支援格式 60。

**資料範圍變更**　結果 ZIP、離線 HTML 及團隊資料庫含已索引檔案的完整原始碼。所有工作區帳號都能搜尋。請依原始碼權限分享。Expert Agent 只提供核准卡片。

核對 SHA256SUMS.txt 後，Mac 使用 `python3 -I CodeCards-6.2.0-Mac.zip`。Mac 需要 Python 3.9+ 與 Git，首次在 Apple Silicon 編譯額外 Delphi 解析器需備妥 Xcode 命令列工具與 ARM64 FPC。Intel Mac 使用內建 Delphi 解析器。Mac 安裝包未經 Apple 公證。Ubuntu x86-64 解壓後使用 `sh install.sh`，也可從原始碼執行 `sh offline/install.sh`。支援 `--undo` 切回上一個程式版本，工作區資料請從備份還原。

## English

**SQL quality**  Open Knowledge and audit in Cards.html or Code → Card in the team workspace. Choose Unresolved sites to group paths by file and line. Open a site to inspect its variants. Top counts cover the entire snapshot. Filter the list by purpose and keyword. Text only shows editor, output and regular expression uses. These SQL_TEXT nodes do not create data links. A later execution gets its own QUERY.

**Review candidates**  SQL*Plus names such as `&&owner..LOT_T` and `&owner..LOT_T` keep symbolic owners. Check the actual deployment before attributing them to a fab. Delphi QuoteIdent recovery accepts a single simple name as a candidate. DUAL, table functions and DDL have separate purpose labels and retain their resolution status. The same totals appear under `summary.sqlQuality` in Knowledge.json. Rebuild or reindex older snapshots to enable the dashboard.

The PL/SQL parser handles a leading local variable named result, DEFAULT inside SQL, and TIMESTAMP qualifiers. Delphi keeps execution calls separate from fragment buffers. Explicit execution rules override text-display heuristics. Stop Studio and back up your workspace before upgrading. Upgrade the team reader first, then rebuild the projects.
