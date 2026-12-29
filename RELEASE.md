# CodeCards Studio v4.1.0

## 4.1.0 團隊問答與人工接手

- 新增[安全與接手](https://weizhe0422.github.io/codecards/guide.html#guard)與[工單情境示範](https://weizhe0422.github.io/codecards/#safety)。
- **升級後團隊問答預設關閉。** 管理員需依系統驗證標註工單及合成問題。通過後每次預覽只可確認一次，五分鐘有效。停用、重啟、換版或證據設定異動後需重新驗證。
- 操作類問題、引用不符或逾時會建立人工接手單。可主動交接、認領、回看原快照證據及結案。只有管理員能查看問答決策紀錄。
- 暫停只涵蓋團隊問答，無法撤回已送出的資料。程式不執行模型回覆。規則可能誤判，引用符合也需要工程師核對。
- 升級前請停止服務、備份工作區。沿用 4.0.1 索引與帳號，在本機 team.sqlite 新增問答紀錄與接手單。切回舊版會失去新功能與限制。

## 先前的工作台改版

- 私人工作台、登入與團隊工作區採用官網的深藍和薄荷綠。解析器、建卡狀態和分支選單可在小螢幕操作。
- 團隊卡片保留檔案位置與行號，支援複製顯示中的片段。卡片關聯和流程圖沿用相同頁首。
- 裝飾、字型與元件不需連線。停用動態效果時，立體卡片保持靜止。
- 從 4.0.0 更新前，先停止服務並備份工作區。安裝後重新啟動，既有設定和索引可以沿用。

[預覽新版工作台](https://weizhe0422.github.io/codecards/studio.html?v=4.1.0)

## 4.0 團隊工作區

先登入 Studio，再開啟「團隊工作區」。本機管理員可登錄多個 Git 分支，依序建立共享索引。系統保留每次建卡快照與人工驗證結果，提供工單搜尋、關聯追蹤、品質趨勢和文件網址對應。支援 Delphi / PL/SQL 與 C# 語法分析。Ubuntu x86-64 內附 Roslyn，Mac 需另建置 C# 工具。詳見操作指南。可將既有單次分析匯入為固定快照。需要持續同步時，請登錄 Git 分支。

- 支援手動輸入文件網址或貼上 title,url,card_id 對應表，不讀取文件內容。
- 增加本機角色、可撤銷登入金鑰、推送佇列、增量解析、候選行缺口、規則核准與回歸檢查。
- 地端問答先預覽證據再送出，核對引用 ID。需在自己的模型與標註集驗收，未宣稱檢索準確率。
- 僅開放本機。未包含對外閘道、SSO 或專案隔離。Roslyn 僅分析語法，不載入私人專案依賴。

[團隊工作區示範](https://weizhe0422.github.io/codecards/team.html) · [測試紀錄](https://github.com/weizhe0422/codecards/actions/runs/52337223285)

匯入快照回放的 17 張歷史工單中，16 張建出目標方法，7 張進入前五名。這是歷史回歸結果，直接登錄 Git 的搜尋結果可能不同。

## 地端 LLM 驗證

在「工作區設定 → 地端模型 → 設定並測試 LLM」輸入內網 OpenAI 相容的完整 Chat Completions URL、模型 ID，選擇 A 或 B，填入金鑰本身。只輸入值，不要附標頭。兩種方式擇一，不會自動改用另一種重試。

- A（預設）送出 `Authorization: Bearer <token>`。
- B 送出 `api-key: <token>`。
- 若端點不用驗證，可留空。請優先使用 HTTPS，可填入主機上的 CA 檔案絕對路徑。測試只送 JSON 格式檢查，不送程式碼。通過後重新載入已開啟的分析頁面。
- 補卡、語意卡、規則庫和工單擴詞共用設定。金鑰只在服務記憶體，重啟服務或更換驗證方式、URL、HTTP 選項或 CA 後需重填。選擇不沿用金鑰並留空儲存即可清除。
- 公用 SQL 元件探索使用獨立的環境設定，`CODECARDS_AUTH_MODE` 可為 `bearer` 或 `api-key`，金鑰由 `CODECARDS_KEY` 提供。請參閱 Layer1/DISCOVERY.md。

## 安裝與升級

Ubuntu 22.04 / 24.04 x86-64 隨附獨立的 CPython 3.12、SQLite / FTS5、OpenSSL、Git、SSH、三套解析器與離線檢索套件。安裝、啟動和建卡不依賴系統 Python，無須 sudo、pip 或外部網路。請使用允許執行程式的家目錄並預留 2 GiB。升級前請備份工作區並停止舊服務。

- 從 [GitHub main](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 安裝，解壓後在 codecards-main 目錄執行 `sh offline/install.sh`。分檔會自動核對並合併。
- 從 Release 安裝，核對 SHA256SUMS.txt 後，將 Ubuntu ZIP 解壓至空目錄並在其中執行 `sh install.sh`。
- Mac 沿用 Python 3.9+ 與 Git，直接執行 `python3 -I CodeCards-4.1.0-Mac.zip`。Apple Silicon 首次建置外部解析器需 Apple 開發工具與原生 FPC。Intel Mac 僅支援內建解析器。Mac 版未經 Apple 公證。

~~~sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

[安裝首頁](https://weizhe0422.github.io/codecards/) · [操作指南](https://github.com/weizhe0422/codecards/blob/main/GUIDE.md)
