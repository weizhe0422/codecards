# CodeCards Studio v5.0.0

[繁體中文](https://weizhe0422.github.io/codecards/guide.html) · [English guide](https://weizhe0422.github.io/codecards/en/guide.html) · [工單回歸明細](https://github.com/weizhe0422/codecards/blob/v5.0.0/REGRESSION.md)

## 從錯誤到呼叫端

- Studio 首頁自動辨識 C#、Delphi、PL/SQL，可手動指定語言與 Delphi 解析器。Mac 與 Ubuntu 隨附 Roslyn。
- 試跑「混合範例」後匯入團隊工作區。搜尋 `BOOK_INVENTORY`，從資料卡開啟「資料流與影響」，即可找出兩個呼叫端。支援上游影響、下游依賴、資料表讀寫與上一版路徑比較。動態 SQL 和名稱歧義需要人工核對。
- 工單搜尋呈現排序依據。17 張已知工單的匯入快照回歸中，Top 5 從 7 張提高到 13 張，Top 1 從 6 張提高到 7 張。這是開發用歷史回歸集，不能外推至新工單。

## 團隊與 Agent

- 「建卡品質」可篩選未審或判錯項目，記錄判定原因、評語與內容變更。舊版已保存的判定仍然保留。
- 在「系統總覽」預覽 CSV 批次登錄，依站點及狀態篩選，選擇分支重試。佇列逐一處理，保留最近成功的快照。已在 500 個小型本機 Git 範例驗證，正式系統吞吐量需另測。
- 新增本機唯讀 HTTP 與 MCP stdio。金鑰依系統發放，只提供最新快照已人工判定正確的卡片，預設不傳回程式片段。此服務與地端模型問答分開控制。

## 安裝與升級

停止舊版，先備份工作區。原有帳號、快照及文件連結可沿用，首次啟動會在 team.sqlite 建立新資料表。重新索引 Git 分支才能取得新解析結果。匯入的固定快照如需最新解析結果，請重新建卡並匯入。切回前一安裝版本可使用 `--undo`，工作區資料需另行還原。

- Apple Silicon / Intel Mac 需 Python 3.9+ 及 Git。執行 `python3 -I CodeCards-5.0.0-Mac.zip`。Apple Silicon 首次編譯額外 Delphi 解析器需 Xcode 工具和 ARM64 FPC。Intel 使用內建 Delphi 解析器。未經 Apple 公證。
- Ubuntu 22.04 / 24.04 x86-64 解壓縮 Ubuntu ZIP 後執行 `sh install.sh`。也可在 main 原始碼目錄執行 `sh offline/install.sh`。
- 以 SHA256SUMS.txt 核對對應安裝包後執行安裝，完成後使用 `~/.local/bin/codecards doctor` 及 `~/.local/bin/codecards start`。團隊人員帳號可閱讀工作區全部系統，僅供受信任的本機環境。

## English

Studio 5 adds mixed C#, Delphi and PL/SQL indexing, bundled Roslyn on Mac and Ubuntu, trace comparisons, review history, bulk registration, and a read-only HTTP and MCP interface for approved evidence. Stop the service and back up your workspace before upgrading. See the English guide above for setup, limits and rollback.
