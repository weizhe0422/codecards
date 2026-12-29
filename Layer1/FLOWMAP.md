# CodeCards Studio 6.0.0 互動流程圖

**6.0 升級**　先備份並停止舊版。重新分析並匯入固定快照，或對 Git 分支重新索引，才能使用知識卡、稽核、C# SQL 報告及全文搜尋。自訂 CODECARDS_ROSLYN 請改用 6.0 執行檔。結果 ZIP、離線 HTML、團隊索引保留完整已索引原始碼。請依權限分享。

[體驗互動流程圖](https://weizhe0422.github.io/codecards/flow.html) · [體驗團隊文件對應](https://weizhe0422.github.io/codecards/team.html)

公開圖書範例有 6 張卡片與 6 條關聯。從 E042 沿 RAISES 回到 PKG_BOOK.RESERVE，查看 BOOK_INVENTORY 的讀取和更新。若要把操作手冊連到這張卡，請在團隊工作區匯入完成的分析，再按「＋ 對應文件」。文件對應保留於團隊資料庫，不會改寫已匯出的流程圖。

## 使用

1. 在工作台開啟圖書範例，或按已完成任務的「互動流程圖」。工單搜尋結果的「追蹤流程」會保留該任務、解析器與卡片編號。
2. 搜尋 E042，選上游，展開 3 層。選取 RAISES、DB_CALL 檢視來源與程式片段。取消「含候選」即可比較尚未確定的部分。雙向模式合併中心的上游和下游，無法推論跨分支的執行次序。密集圖可縮小層數，從右側重新指定中心。
3. 選取兩張卡片，分別按「設為起點」、「設為終點」，指定可抵達或直接關聯類型。檢查會優先尋找全靜態路徑，另行標出包含候選、證據不符、無路徑或端點有歧義的情況。結果僅適用於本份靜態圖，無法證明執行時行為或正式環境部署。匯出規則後可在同一系統新快照重新匯入。規則依卡別、完整名稱和相對檔案路徑比對，重新命名或同名多載需重新確認。
4. 自 2.7 起，單次分析的任務在清除暫存前比對 Git 提交、完整檔案 SHA-256 與片段行號，報告位於 result.zip 的 evidence-check.json。每個解析器各有 FlowMap.html，次要解析器位於 parsers 子目錄。舊版及自行匯入的 layer1.json 僅顯示快照片段，沒有 Git 核對紀錄。核對狀態為當時紀錄，不提供防竄改簽章。
5. 「離線互動 HTML」保留完整圖譜、中心、原始碼片段及規則。「目前圖面 SVG」保留可見圖形。「關聯及證據 JSON」只保留可見卡片、關聯及對應證據。Archify Workflow JSON 採 schema_version 2 自動版面，含名稱、位置和候選標註，不包含原始碼片段、遠端連結或可直接用於 Archify CLI 進行原始碼驗證的 citations。匯出檔案均請依原始碼存取權限管理。

此版採用 CodeCards 自有離線檢視器，無須啟動 Archify、LLM 或 Parser Agent。格式參考 https://github.com/tt-a1i/archify 。測試可在程式目錄執行 python3 -B -m unittest test_atlas 與 node test_atlas.js 。使用介面無需 Node。
