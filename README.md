# CodeCards Studio v2.7.2

[安裝首頁](https://weizhe0422.github.io/codecards/) · [互動流程圖](https://weizhe0422.github.io/codecards/flow.html) · [Release](https://github.com/weizhe0422/codecards/releases/tag/v2.7.2) · [操作指南](GUIDE.md)

將 Delphi / Pascal 和 Oracle PL/SQL 靜態解析成程式卡、資料卡及錯誤卡。從 E042 等錯誤訊息反查呼叫方法與資料表，點選節點或連線可核對 Git 版本、檔案與原始碼行號。候選關聯以虛線呈現，無法據此判定執行時行為。

示範專案以虛構的圖書館為背景。讀者申請的冊數超過可用庫存時，預約程序會回報 E042。

## 線上安裝

在個人帳號準備 Python 3.9+、Git 和 curl。先停止現有 Studio 並備份工作區。可先[檢閱腳本](docs/install.sh)。安裝器自動選擇平台、驗證下載內容，安裝至個人目錄。

    curl -fsSL https://weizhe0422.github.io/codecards/install.sh | sh
    ~/.local/bin/codecards start

## ZIP 離線安裝

### Ubuntu 從原始碼目錄安裝

如果環境可存取 GitHub 原始碼，請使用 main 分支的 [offline 目錄](offline/) 內的 最新版 `CodeCards-*-Ubuntu.zip` 和 [SHA-256](offline/SHA256SUMS.txt)。這兩個檔案已直接納入 Git，安裝時無須連線至 Releases。

從 GitHub 選擇 **Code → Download ZIP** 時，先解壓縮外層的 `codecards-main.zip`，保留裡面的安裝 ZIP。若已用 Git 取得 main，直接從專案根目錄執行即可。升級前請備份工作區並停止舊服務。

~~~sh
cd offline &&
sha256sum -c SHA256SUMS.txt &&
python3 -I CodeCards-*-Ubuntu.zip
~~~

安裝完成後執行 `~/.local/bin/codecards start`。請從 main 取得安裝包。版本標籤的原始碼快照建立於同步之前，可能仍含前一版安裝包。

#### 發布後自動同步

[Sync Ubuntu offline installer](https://github.com/weizhe0422/codecards/actions/workflows/sync-ubuntu.yml) 在正式版發布時同步 GitHub 標示為 Latest 的版本。發布者先上傳 `CodeCards-X.Y.Z-Ubuntu.zip` 及 `SHA256SUMS.txt`，確認 `vX.Y.Z` 標籤的 `docs/SHA256SUMS.txt` 也含有相符的 Ubuntu 檢查碼，再發布。草稿與預發行版不會更新安裝包。

驗證成功後，工作流程會在 main 的同一筆提交中替換上一版安裝包與檢查碼。相同內容不會重複提交。檢查失敗、單檔超過 100 MiB、版本倒退或推送衝突時，遠端保留原有檔案。排除問題後，可在上方 Actions 頁面選擇 **Run workflow → main** 補同步。

### 從 Release 下載

[Mac ZIP](https://github.com/weizhe0422/codecards/releases/download/v2.7.2/CodeCards-2.7.2-Mac.zip) · [Ubuntu ZIP](https://github.com/weizhe0422/codecards/releases/download/v2.7.2/CodeCards-2.7.2-Ubuntu.zip) · [SHA-256](https://weizhe0422.github.io/codecards/SHA256SUMS.txt)

將對應的安裝 ZIP 和檢查碼下載後移入目標環境。GitHub 自動產生的 Source code ZIP 僅用於取得專案原始碼。若瀏覽器已解壓縮，改用含 __main__.py 的目錄路徑。

### macOS

    python3 -I CodeCards-2.7.2-Mac.zip

Apple Silicon 自動沿用已通過校驗的舊版 ARM64 解析器，或使用事先備妥的 Xcode Command Line Tools 與 ARM64 Free Pascal 編譯隨附的源碼。安裝器不會代裝系統工具。沒有 FPC 時仍可使用內建解析器，有可用 Apple 工具鏈時另可使用 Tree-sitter。Intel Mac 僅提供內建解析器。請用原生終端機執行。指定 --rebuild 可重新編譯，--require-all 僅在三套解析器可用時切換版本。

### Ubuntu

    python3 -I CodeCards-2.7.2-Ubuntu.zip

Ubuntu x86-64，建議 glibc 2.34 以上，需允許在安裝目錄執行二進位檔。選用的離線神經檢索套件限 Linux x86-64、CPython 3.12 及 libseccomp.so.2。一般建卡不需要模型、pip、雲端 API 或常駐解析服務。

## 開始使用

    ~/.local/bin/codecards doctor
    ~/.local/bin/codecards start

doctor 若有外部解析器未就緒會回傳 2。可單獨使用內建解析器。登入碼顯示在服務終端機，預設只監聽本機。先跑圖書範例，點「互動流程圖」，搜尋 E042，展開三層上游，再點選 DB_CALL 查看候選關聯。亦可依安裝首頁指示將四個範例檔案建立成本機 Git 儲存庫。請只處理有權存取的原始碼。結果含片段，需依原始碼權限保管。

若已有受管理的舊版本，停止服務後以同一安裝命令加 --undo 可切回前一版本。此操作不還原工作區資料。

## 原始碼及建置

- Layer1/ 包含服務、工作台、三套解析器的整合、測試與回歸資料。詳見 [流程圖](Layer1/FLOWMAP.md)、[解析器](Layer1/native/BUILD.md) 及 [第三方來源](THIRD_PARTY.md)。
- tools/installer.py 是平台 ZIP 入口。tools/build.py 離線產生 dist/ 的安裝包及 docs/ 的安裝頁與檢查碼。Linux 檢索執行環境及模型隨 Ubuntu 安裝包提供。從 Git 建置兩套安裝包前，先取得該 ZIP，依下方指令核對並還原至 vendor/。一般建卡無需這一步。
- docs/ 為 GitHub Pages 內容。demo/ 為靜態範例，不含正式環境設定。

~~~sh
python3 -B tools/restore_models.py offline/CodeCards-*-Ubuntu.zip
python3 -B tools/build.py
python3 -B tools/test_mac.py
(cd Layer1 && python3 -EsB -X utf8 -m unittest -q && node test_atlas.js)
~~~

完整原生解析器回歸以 Linux x86-64 為基準。Node 僅用於測試。舊實驗報告保留原測試條件。
