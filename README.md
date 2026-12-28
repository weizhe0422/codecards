# CodeCards Studio v4.0.0

[安裝首頁](https://weizhe0422.github.io/codecards/) · [互動流程圖](https://weizhe0422.github.io/codecards/flow.html) · [Release](https://github.com/weizhe0422/codecards/releases/tag/v4.0.0) · [操作指南](GUIDE.md)

將 Delphi / Pascal 和 Oracle PL/SQL 靜態解析成程式卡、資料卡及錯誤卡。從 E042 等錯誤訊息反查呼叫方法與資料表，點選節點或連線可核對 Git 版本、檔案與原始碼行號。候選關聯以虛線呈現，無法據此判定執行時行為。

示範專案以虛構的圖書館為背景。讀者申請的冊數超過可用庫存時，預約程序會回報 E042。

## 4.0 團隊工作區

先登入 Studio，再開啟「團隊工作區」。本機管理員可登錄多個 Git 分支，依序建立共享索引。系統保留每次建卡快照與人工驗證結果，提供工單搜尋、關聯追蹤、品質趨勢和文件網址對應。支援 Delphi / PL/SQL 與 C# 語法分析。Ubuntu x86-64 內附 Roslyn，Mac 需另建置 C# 工具。詳見操作指南。原有單次分析仍可獨立使用，團隊索引須重新登錄專案。

## 線上安裝

線上安裝需要 curl。Mac 另需 Python 3.9+ 與 Git。先停止現有 Studio 並備份工作區。可先[檢閱腳本](docs/install.sh)。安裝器自動選擇平台、驗證下載內容，安裝至個人目錄。

    curl -fsSL https://weizhe0422.github.io/codecards/install.sh | sh
    ~/.local/bin/codecards start

## ZIP 離線安裝

### Ubuntu 從原始碼目錄安裝

取得 [main ZIP](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 後解壓縮，在 codecards-main 目錄執行。也可用 Git 取得 main。保留 [offline](offline/) 內所有檔案，不需逐一解壓分檔。升級前先停止服務、備份工作區。

~~~sh
sh offline/install.sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

適用 Ubuntu 22.04、24.04 x86-64。安裝器自動核對分檔及完整 ZIP，再於家目錄啟用 Python 3.12、SQLite、OpenSSL 及 Git。無需系統 Python、sudo、pip、unzip 或網路。需要可執行程式的家目錄、標準 shell、coreutils、tar 和 gzip，建議預留 2 GiB。企業 CA 請沿用主機信任設定或指定 SSL_CERT_FILE。

#### 發布後自動同步

[Sync Ubuntu offline installer](https://github.com/weizhe0422/codecards/actions/workflows/sync-ubuntu.yml) 在正式版發布時同步 GitHub 標示為 Latest 的版本。發布者先上傳 `CodeCards-X.Y.Z-Ubuntu.zip` 及 `SHA256SUMS.txt`，確認 `vX.Y.Z` 標籤的 `docs/SHA256SUMS.txt` 也含有相符的 Ubuntu 檢查碼，再發布。草稿與預發行版不會更新安裝包。

驗證成功後，工作流程會在 main 的同一筆提交中替換上一版安裝包與檢查碼。相同內容不會重複提交。檢查失敗、完整安裝檔超過 512 MiB、版本倒退或推送衝突時，遠端保留原有檔案。排除問題後，可在上方 Actions 頁面選擇 **Run workflow → main** 補同步。

### 從 Release 下載

[Mac ZIP](https://github.com/weizhe0422/codecards/releases/download/v4.0.0/CodeCards-4.0.0-Mac.zip) · [Ubuntu ZIP](https://github.com/weizhe0422/codecards/releases/download/v4.0.0/CodeCards-4.0.0-Ubuntu.zip) · [SHA-256](https://weizhe0422.github.io/codecards/SHA256SUMS.txt)

將對應的安裝 ZIP 和檢查碼下載後移入目標環境。SHA256SUMS.txt 對應 Release 安裝包。offline/SHA256SUMS.txt 對應分檔，offline/Ubuntu.sha256 對應合併後的完整原檔。

### macOS

    python3 -I CodeCards-4.0.0-Mac.zip

Apple Silicon 自動沿用已通過校驗的舊版 ARM64 解析器，或使用事先備妥的 Xcode Command Line Tools 與 ARM64 Free Pascal 編譯隨附的源碼。安裝器不會代裝系統工具。沒有 FPC 時仍可使用內建解析器，有可用 Apple 工具鏈時另可使用 Tree-sitter。Intel Mac 僅提供內建解析器。請用原生終端機執行。指定 --rebuild 可重新編譯，--require-all 僅在三套解析器可用時切換版本。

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

## 原始碼及建置

- Layer1/ 包含服務、工作台、三套解析器的整合、測試與回歸資料。詳見 [流程圖](Layer1/FLOWMAP.md)、[解析器](Layer1/native/BUILD.md) 及 [第三方來源](THIRD_PARTY.md)。
- tools/installer.py 是平台 ZIP 入口。tools/build.py 離線產生 dist/ 的安裝包及 docs/ 的安裝頁與檢查碼。Linux 檢索執行環境及模型隨 Ubuntu 安裝包提供。從 Git 建置兩套安裝包前，先取得該 ZIP，依下方指令核對並還原至 vendor/。一般建卡無需這一步。
- docs/ 為 GitHub Pages 內容。demo/ 為靜態範例，不含正式環境設定。

~~~sh
(cd offline && sha256sum -c SHA256SUMS.txt && cat CodeCards-*-Ubuntu.zip.??? > ../ubuntu.zip)
python3 -B tools/restore_models.py ubuntu.zip
python3 -m zipfile -e ubuntu.zip tmp-build
cp tmp-build/runtime.tar.gz vendor/
python3 -B tools/build.py
python3 -B tools/test_mac.py
(cd Layer1 && python3 -EsB -X utf8 -m unittest -q && node test_atlas.js)
~~~

完整原生解析器回歸以 Linux x86-64 為基準。Node 僅用於測試。舊實驗報告保留原測試條件。
