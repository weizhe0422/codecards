# CodeCards Studio v6.2.0

[預覽新版工作台](https://weizhe0422.github.io/codecards/studio.html?v=6.2.0)　私人與團隊介面採用相同的視覺設計。升級前請停止服務並備份工作區，既有帳號與快照可沿用。請重新索引或重新分析舊專案以啟用 6.2 功能。

[安裝首頁](https://weizhe0422.github.io/codecards/) · [團隊工作區示範](https://weizhe0422.github.io/codecards/team.html) · [互動流程圖](https://weizhe0422.github.io/codecards/flow.html) · [Release](https://github.com/weizhe0422/codecards/releases/tag/v6.2.0) · [線上操作指南](https://weizhe0422.github.io/codecards/guide.html) · [離線文字版](GUIDE.md)

將 Delphi / Pascal、Oracle PL/SQL 與 C# 轉成程式卡、資料卡及錯誤卡。從 E042 等錯誤訊息反查呼叫方法與資料表，點選節點或連線可核對 Git 版本、檔案與原始碼行號。候選關聯以虛線呈現，無法據此判定執行時行為。

示範專案以虛構的圖書館為背景。讀者申請的冊數超過可用庫存時，預約程序會回報 E042。

## 6.2 SQL 稽核

**SQL 解析品質**　開啟卡片關聯的「知識卡與建卡稽核」，或團隊工作區的 Code → Card。選擇「未解析位置」，按檔案與行號看哪些位置分支最多。點選一個位置展開各條路徑。上方指標顯示整份快照的資料，下方依用途和關鍵字篩選。要檢查編輯器、輸出或正規表示式的字串，選「僅文字證據」。這類 SQL_TEXT 不建立讀寫關聯，若後續執行，另在執行點建立 QUERY。

**候選判讀**　SQL*Plus 的 `&&owner..LOT_T` 和 `&owner..LOT_T` 會保留擁有者變數，不能據此判斷廠區。Delphi 的 `QuoteIdent` 僅在能辨識單一簡單名稱時還原為候選。查詢內的 DUAL、表函式與物件異動各有用途標示，仍保留原解析狀態。`Knowledge.json` 的 `summary.sqlQuality` 提供相同統計。重新建卡或重新索引後才有大盤。

## 6.2 從程式碼建卡

搜尋資料表時，查看每個執行位置的 QUERY。Delphi 表單、跨方法組字串及 PL/SQL 例外處理可有多個候選。相同資料表的關聯會合併，已知與未解析的 SQL 路徑會分開保留。具名 DBMS_SQL.PARSE 依 statement 取值，Delphi StringReplace 依旗標值決定替換次數。

**升級順序**　先停服務並備份工作區，升級團隊匯入端，再升級 Studio。對舊分支重新索引，對固定快照重新建卡並匯入。含 trigger、view 或 component 的原生匯出使用 1.2.0，v6.0 無法直接讀取。一般輸出沿用 1.1.0。

[6 個永久反例及驗證範圍](SQL61-VALIDATION.md) · [逐案差異](validation/sql61/fixed.csv) · [相容匯出](https://weizhe0422.github.io/codecards/guide.html#knowledge) · [English](https://weizhe0422.github.io/codecards/en/guide.html#knowledge)

在 Studio 或離線 Cards.html 展開「知識卡與建卡稽核」。團隊工作區選 Code → Card。用 QUERY 查每個 SQL 分支，再沿 DATA、COLUMN 與 RULE 找到資料表、欄位來源和條件。輸入已確認的 [離線資料字典](Layer1/catalog.example.json) 可追查同義詞和檢視表。建卡不需連線到資料庫。

- [操作與限制](GUIDE.md#從程式碼追到欄位與規則) · [57 個回歸範例](Layer1/sql57.json) · [測試](Layer1/test_v6.py)
- Studio、團隊 Git 和批次共用建卡引擎。請比較相同提交、範圍、解析器與規則。舊快照需要重新分析。
- 高階卡片為來源證據或候選，個別訊號行可能誤報。請依實際權限分享含程式碼的輸出。

## 從 C# 查 Oracle 資料表

[57 個互動範例](https://weizhe0422.github.io/codecards/#sql) · [SQL 操作指南](https://weizhe0422.github.io/codecards/guide.html#sql) · [English](https://weizhe0422.github.io/codecards/en/guide.html#sql) · [回歸清單](SQL-REGRESSION.md)

使用 Studio 重新分析或重新索引 Git。在卡片關聯或互動流程圖輸入表名，同時查詢資料卡與原始碼。團隊工作區請選「全部類別」並展開原文命中。「建卡品質」提供 SQL 解析覆蓋率、未解析原因與可回查的檔案和行號。

- Roslyn 還原 C# 字串、StringBuilder、插值、常數及可辨識的跨方法呼叫。涵蓋 OracleCommand、Dapper 與可指定的 DAL。
- 以 Oracle SQL 查詢樹解析 CTE、別名、巢狀 SELECT、逗號連接、引號、DB Link 和 MERGE。保留候選與未解析原因，請核對動態表名及執行時參數。
- 結果 ZIP、離線 HTML 與團隊索引保存已索引檔案的完整原始碼。這個工作區所有團隊帳號都能查詢，請依原始碼權限決定分享範圍。原文命中不會自動提供給 Agent。

## 團隊分析與 Expert Agent

從 Studio 登入「團隊工作區」。第一次使用，先在首頁執行「混合範例」，再到「系統與佇列」匯入完成的工作。搜尋 `BOOK_INVENTORY`，從資料卡開啟「資料流與影響」，選上游追到 C# 與 Delphi 的呼叫方法。

| 工作 | 入口 | 核對重點 |
|---|---|---|
| 分析改版 | [資料流與影響](GUIDE.md#影響追蹤與審核) | 快照、變更、檔名、行號、候選關聯 |
| 驗證工單 | 工單與卡片 → 設為此工單正解 | 搜尋依據、前五名和歷史回歸 |
| 評卡 | 建卡品質 → 查看有誤 | 備註、原因、內容指紋、待重審 |
| 管理系統 | [系統總覽](GUIDE.md#批次管理系統) | [系統 CSV](docs/systems.csv)、站點、分支、佇列 |
| 提供已審證據 | [Expert Agent](GUIDE.md#expert-agent) | 本機唯讀 HTTP 與 MCP stdio，金鑰依系統發放 |

[中文手冊](GUIDE.md) · [English guide](GUIDE.en.md) · [升級說明](RELEASE.md) · [工單回放明細](REGRESSION.md)

## 混合建卡

首頁選「混合範例」或「Git 儲存庫」，預設自動辨識 C#、Delphi 和 PL/SQL。也可勾選語言，並調整 Delphi 解析器順序。Roslyn 及其執行環境已隨附於 Mac 和 Ubuntu 安裝包。試跑後搜尋 E042，沿 PKG_BOOK.RESERVE 核對兩個呼叫來源。候選連線需要工程師確認。

[English guide](GUIDE.en.md) · [Mixed-language preview](https://weizhe0422.github.io/codecards/en/studio.html)

## 快速入口

[試看三種工單情境](https://weizhe0422.github.io/codecards/#safety) · [安全與接手](https://weizhe0422.github.io/codecards/guide.html#guard)

團隊問答預設關閉。每個系統先回放標註工單及驗證合成問題，再逐次核對送出的證據。操作類問題、模型逾時與不明引用轉交人工。管理員可暫停問答，審核者與編輯者可認領、核對並結案。查卡和手動交接不需模型。

[版本功能速查](https://weizhe0422.github.io/codecards/guide.html#overview) · [Ubuntu 升級](https://weizhe0422.github.io/codecards/guide.html#ubuntu) · [地端 LLM](https://weizhe0422.github.io/codecards/guide.html#llm) · [團隊權限](https://weizhe0422.github.io/codecards/guide.html#roles)

官網的三層卡片可以直接操作。選擇程式卡、資料卡或錯誤卡，再按下方的「流程圖」，即可從對應節點查看原始碼行號與關聯。支援鍵盤和觸控操作。

## 先選擇工作方式

| 想完成的工作 | 從哪裡開始 |
|---|---|
| 比較 Delphi 解析器、檢視原始碼覆蓋率 | Studio 的單次分析。勾選順序決定主解析器 |
| 讓團隊查詢已完成的分析 | 團隊工作區 → 系統與佇列 → 匯入既有 Studio 分析。複製主解析器快照，原工作不變 |
| 持續追蹤 Git 分支 | 團隊工作區 → 系統與佇列 → 登錄系統。再次同步時重用未變更檔案 |
| 將操作手冊連到錯誤卡 | 工單與卡片 → ＋ 對應文件，或在「文件對應」貼上 [CSV 範例](docs/document-links.csv) |
| 由工單定位程式碼 | 選系統與版本，輸入錯誤碼、資料表或方法名，再按關聯回到來源。管理員驗證後可逐次確認送出 |

團隊帳號可讀取此工作區的全部系統。匯入前先確認分享範圍。服務預設只監聽本機，文件僅保存手動對應，金鑰只保留在服務記憶體。詳見[線上操作指南](https://weizhe0422.github.io/codecards/guide.html) · [離線文字版](GUIDE.md)。

### 兩份圖書範例

[網頁示範](https://weizhe0422.github.io/codecards/team.html)與下載的四檔專案共 6 張卡、6 條關聯。Studio 內建圖書範例包含額外元件，共 10 張卡、8 條關聯。兩者都能追查 `E042`。

## 線上安裝

線上安裝需要 curl。Mac 另需 Python 3.9+ 與 Git。先停止現有 Studio 並備份工作區。可先[檢閱腳本](docs/install.sh)。安裝器自動選擇平台、驗證下載內容，安裝至個人目錄。

    curl -fsSL https://weizhe0422.github.io/codecards/install.sh | sh
    ~/.local/bin/codecards start

## ZIP 離線安裝

### Ubuntu 從原始碼目錄安裝

取得 [main ZIP](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 後解壓縮，在 codecards-main 目錄執行。v6.2.0 有四個分卷（.001 至 .004），全部留在同一個 offline 目錄。也可用 Git 取得 main。保留 [offline](offline/) 內所有檔案，不需逐一解壓分檔。升級前先停止服務、備份工作區。

~~~sh
sh offline/install.sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

適用 Ubuntu 22.04、24.04 x86-64。安裝器自動核對分檔及完整 ZIP，再於家目錄啟用 Python 3.12、SQLite、OpenSSL、Git 及獨立的 .NET 10 / Roslyn C# 解析工具。無需系統 Python、sudo、pip、unzip 或網路。需要可執行程式的家目錄、標準 shell、coreutils、tar 和 gzip，建議預留 2 GiB。企業 CA 請沿用主機信任設定或指定 SSL_CERT_FILE。

#### 發布後自動同步

[Sync Ubuntu offline installer](https://github.com/weizhe0422/codecards/actions/workflows/sync-ubuntu.yml) 在正式版發布時同步 GitHub 標示為 Latest 的版本。發布者先上傳 `CodeCards-X.Y.Z-Ubuntu.zip` 及 `SHA256SUMS.txt`，確認 `vX.Y.Z` 標籤的 `docs/SHA256SUMS.txt` 也含有相符的 Ubuntu 檢查碼，再發布。草稿與預發行版不會更新安裝包。

驗證成功後，工作流程會在 main 的同一筆提交中替換上一版安裝包與檢查碼。相同內容不會重複提交。檢查失敗、完整安裝檔超過 512 MiB、版本倒退或推送衝突時，遠端保留原有檔案。排除問題後，可在上方 Actions 頁面選擇 **Run workflow → main** 補同步。

### 從 Release 下載

[Mac ZIP](https://github.com/weizhe0422/codecards/releases/download/v6.2.0/CodeCards-6.2.0-Mac.zip) · [Ubuntu ZIP](https://github.com/weizhe0422/codecards/releases/download/v6.2.0/CodeCards-6.2.0-Ubuntu.zip) · [SHA-256](https://weizhe0422.github.io/codecards/SHA256SUMS.txt)

將對應的安裝 ZIP 和檢查碼下載後移入目標環境。SHA256SUMS.txt 對應 Release 安裝包。offline/SHA256SUMS.txt 對應分檔，offline/Ubuntu.sha256 對應合併後的完整原檔。

### macOS

    python3 -I CodeCards-6.2.0-Mac.zip

Apple Silicon 自動沿用已通過校驗的舊版 ARM64 解析器，或使用事先備妥的 Xcode Command Line Tools 與 ARM64 Free Pascal 編譯隨附的源碼。安裝器不會代裝系統工具。沒有 FPC 時仍可使用內建解析器，有可用 Apple 工具鏈時另可使用 Tree-sitter。Intel Mac 的 Delphi 分析僅提供內建解析器。macOS 隨附兩種架構的 [Roslyn](GUIDE.md#roslyn)，安裝時啟用相符版本。請用原生終端機執行。指定 --rebuild 可重新編譯，--require-all 僅在三套解析器可用時切換版本。

### Ubuntu

將 Ubuntu ZIP 解壓縮至空目錄，在其中執行下列指令。無需在目標機執行 Python 指令。

    sh install.sh

## 開始使用

    ~/.local/bin/codecards doctor
    ~/.local/bin/codecards start

doctor 若有外部解析器未就緒會回傳 2。可單獨使用內建解析器。登入碼顯示在服務終端機，預設只監聽本機。先跑圖書範例，點「互動流程圖」，搜尋 E042，展開三層上游，再點選 DB_CALL 查看候選關聯。亦可依安裝首頁指示將四個範例檔案建立成本機 Git 儲存庫。請只處理有權存取的原始碼。結果含片段，需依原始碼權限保管。

若已有受管理的舊版本，停止服務後以同一安裝命令加 --undo 可切回前一版本。此操作不還原工作區資料。

## 地端 LLM 驗證

在「工作區設定 → 地端模型 → 設定並測試 LLM」輸入內網 OpenAI 相容的完整 Chat Completions URL、模型 ID，選擇 A 或 B，填入金鑰本身。只輸入值，不要附標頭。兩種方式擇一，不會自動改用另一種重試。

- A（預設）送出 `Authorization: Bearer <token>`。
- B 送出 `api-key: <token>`。
- 若端點不用驗證，可留空。請優先使用 HTTPS，可填入主機上的 CA 檔案絕對路徑。測試只送 JSON 格式檢查，不送程式碼。通過後重新載入已開啟的分析頁面。
- 補卡、語意卡、規則庫和工單擴詞共用設定。金鑰只在服務記憶體，重啟服務或更換驗證方式、URL、HTTP 選項或 CA 後需重填。選擇不沿用金鑰並留空儲存即可清除。
- 公用 SQL 元件探索使用獨立的環境設定，`CODECARDS_AUTH_MODE` 可為 `bearer` 或 `api-key`，金鑰由 `CODECARDS_KEY` 提供。請參閱 Layer1/DISCOVERY.md。

## 搜尋實測範圍

[17 張歷史工單回放](REGRESSION.md)使用修復前的 Tree-sitter Pascal 匯入快照。16 張建出目標方法，7 張排第一，13 張進入前五名。HeidiSQL #1557 排名第一。這組資料參與過排序調整，無法據此推估新專案或直接登錄 Git 的表現。

## 原始碼及建置

- Layer1/ 包含服務、工作台、三套解析器的整合、測試與回歸資料。詳見 [流程圖](Layer1/FLOWMAP.md)、[解析器](Layer1/native/BUILD.md) 及 [第三方來源](THIRD_PARTY.md)。
- tools/installer.py 是平台 ZIP 入口。tools/build.py 離線產生 dist/ 的安裝包及 docs/ 的安裝頁與檢查碼。Linux 檢索執行環境及模型隨 Ubuntu 安裝包提供。從 Git 建置兩套安裝包前，先取得該 ZIP，依下方指令核對並還原至 vendor/。一般建卡無需這一步。
- docs/ 為 GitHub Pages 內容。demo/ 為靜態範例，不含正式環境設定。

~~~sh
(cd offline && sha256sum -c SHA256SUMS.txt && cat CodeCards-*-Ubuntu.zip.??? > ../ubuntu.zip)
python3 -B tools/restore_models.py ubuntu.zip
python3 -m zipfile -e ubuntu.zip tmp-build
cp tmp-build/runtime.tar.gz vendor/
# Build on Linux x64 with .NET 10 SDK. Restore required NuGet dependencies first.
bash tools/add_roslyn.sh
export CODECARDS_ROSLYN="$PWD/vendor/linux-x64/CodeCards.Roslyn"
python3 -IB tools/studio_assets.py
python3 -IB tools/studio_preview.py
python3 -B tools/build.py
python3 -B tools/test_mac.py
(cd Layer1 && python3 -EsB -X utf8 -m unittest -q && node test_atlas.js)
~~~

完整原生解析器回歸以 Linux x86-64 為基準。Node 僅用於測試。舊實驗報告保留原測試條件。
