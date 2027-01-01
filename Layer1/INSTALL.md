# CodeCards Studio 6.1.0 安裝指南

**團隊匯入**　先升級工作區，再更新 Studio。一般卡片採 1.1.0，含 view、trigger、component 的卡片採 1.2.0。舊版工具的相容匯出見 CARD_SPEC.md。

**6.1 升級**　先備份並停止舊版。重新分析並匯入固定快照，或對 Git 分支重新索引，才能使用知識卡、稽核、C# SQL 報告及全文搜尋。自訂 CODECARDS_ROSLYN 請改用 6.0 執行檔。結果 ZIP、離線 HTML、團隊索引保留完整已索引原始碼。請依權限分享。

[安裝首頁](https://weizhe0422.github.io/codecards/) · [團隊工作區示範](https://weizhe0422.github.io/codecards/team.html) · [流程圖](https://weizhe0422.github.io/codecards/flow.html)

**6.1 團隊工作區**　系統總覽支援 CSV 批次登錄。開啟卡片可追蹤改版影響、審核內容及查閱歷史。Expert Agent 只查詢已審核的卡片，請參閱 GUIDE.md。

**團隊問答**　升級後預設關閉。在「安全與接手」回放至少一筆標註工單並驗證合成問題。查卡與人工交接無須模型。完整步驟請見安裝包 GUIDE.md。

第一次使用可直接在 Studio 選「圖書範例」，無須 GitHub 或地端模型。首頁可選「混合範例」或 Git 分支，自動偵測 C#、Delphi / Pascal 與 PL/SQL。Mac 與 Ubuntu 已隨附 Roslyn。需要文件連結、多人審核或追蹤分支時，請開啟「團隊工作區」。

## Ubuntu 安裝與升級

使用一般帳號。Ubuntu 22.04 / 24.04 x86-64 隨附 Python 3.12、SQLite、OpenSSL、Git、.NET 10、Roslyn 以及離線檢索依賴。請準備可執行二進位檔的家目錄、標準 shell、coreutils、tar 和 gzip。生成式模型由內部服務提供。

先停止舊版服務。預設沿用 ~/.codecards-layer1，更新前請備份。若需完全獨立的試用資料夾，請在安裝及後續每次操作前，於該終端機執行以下指令。

```sh
export CODECARDS_HOME="$HOME/.codecards-trial"
```

取得 main 原始碼 ZIP 並解壓縮，在 codecards-main 目錄執行，保留 offline/ 中的安裝腳本、檢查碼和所有分卷。v6.1.0 有 .001 到 .004 四卷，安裝器會核對及合併。若改用完整的 Ubuntu Release ZIP，請核對 SHA-256 後解壓縮至空目錄，在其內執行 sh install.sh 取代第一行。安裝不需 sudo、pip 或外部網路。

~~~sh
sh offline/install.sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

若出現 `No module named _sqlite3`，請改用上方安裝命令及 `~/.local/bin/codecards` 入口，避免用主機 Python 直接執行程式碼。若出現 Permission denied，請確認家目錄可執行二進位檔。檢查碼失敗時請重新取得同一版本的完整 offline 目錄。

加上 --no-setup 可跳過終端設定，在網頁完成。安裝成功後可移除下載與解壓的副本。更新失敗請保留舊版，若有上一版切換紀錄可停止服務後執行 sh offline/install.sh --undo。切回 2.7.x 仍需要舊版的系統 Python。

1. **工作區**　設定名稱、預設分支及範例或 Git 來源。
2. **解析器**　用方向鍵移動、空白鍵勾選、Enter 確認、Esc 退出。文字終端可輸入逗號分隔的序號。第一套產生主卡片，其餘用於比較。PL/SQL 使用共用解析器，三套選項只切換 Delphi 前端。
3. **服務**　預設埠為 8867，0 會自動分配。建議完成後清除暫存副本。
4. **確認**　核對後儲存。網頁和終端共用設定，埠號變更在重啟後生效。取消設定不會移除已安裝的程式。

Studio 在前景執行，僅監聽 127.0.0.1。輸入終端顯示的登入碼，請勿對外分享。可在另一個終端使用相同帳號與工作區查詢登入碼。登出使此服務現有瀏覽器工作階段失效。關閉分頁不會停止服務，請等任務完成後按 Ctrl+C。每次重啟會換登入碼。

```sh
~/.local/bin/codecards token
~/.local/bin/codecards status
~/.local/bin/codecards console
~/.local/bin/codecards setup
```

編輯終端設定前請先停止服務。若需非互動初始設定，執行 `~/.local/bin/codecards setup --defaults`，已有設定時會拒絕覆寫。

## macOS 安裝

先停止舊服務並備份工作區。準備 Python 3.9 以上、Git 及對應版本的 Mac ZIP。在下載目錄執行下列命令。

~~~sh
python3 -I CodeCards-6.1.0-Mac.zip
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

Apple Silicon 首次使用外部 Delphi 解析器需 Apple 開發工具及 ARM64 Free Pascal。Intel Mac 可使用內建 Delphi 解析器。C# 另見 [Roslyn 設定](#roslyn)。

## 團隊工作區

管理員登入 Studio，選「團隊工作區 → 系統與佇列」。匯入既有分析可共用一份固定快照。要持續追蹤分支，請登錄 Git 系統。Ubuntu x86-64 已隨附 .NET 10 / Roslyn。所有團隊帳號可讀取所有系統資料，請確認分享範圍。文件僅記錄標題和網址，支援手動對應與 CSV 貼上匯入。

詳細操作、權限與 混合語言操作請見安裝包根目錄 GUIDE.md 或[線上手冊](https://github.com/weizhe0422/codecards/blob/main/GUIDE.md)。

## 地端 LLM 驗證

在「工作區設定 → 地端模型 → 設定並測試 LLM」輸入內網 OpenAI 相容的完整 Chat Completions URL、模型 ID，選擇 A 或 B，填入金鑰本身。只輸入值，不要附標頭。兩種方式擇一，不會自動改用另一種重試。

- A（預設）送出 `Authorization: Bearer <token>`。
- B 送出 `api-key: <token>`。
- 若端點不用驗證，可留空。請優先使用 HTTPS，可填入主機上的 CA 檔案絕對路徑。測試只送 JSON 格式檢查，不送程式碼。通過後重新載入已開啟的分析頁面。
- 補卡、語意卡、規則庫和工單擴詞共用設定。金鑰只在服務記憶體，重啟服務或更換驗證方式、URL、HTTP 選項或 CA 後需重填。選擇不沿用金鑰並留空儲存即可清除。
- 公用 SQL 元件探索使用獨立的環境設定，`CODECARDS_AUTH_MODE` 可為 `bearer` 或 `api-key`，金鑰由 `CODECARDS_KEY` 提供。請參閱 Layer1/DISCOVERY.md。

## 無桌面的 Ubuntu

若網路政策允許 SSH 轉送，Ubuntu 執行第一個指令，工作站執行第二個指令，將 user 和 ubuntu-host 改成實際帳號及主機。

```sh
~/.local/bin/codecards start --no-browser --port 8867
ssh -N -L 127.0.0.1:8867:127.0.0.1:8867 user@ubuntu-host
```

工作站以瀏覽器開啟 http://127.0.0.1:8867/ 並輸入登入碼。分支路徑、Git 憑證及 CA 憑證均以 Ubuntu 主機為準。

## Studio 單次分析

先選「圖書範例」，依序勾選 CodeCards、DelphiAST、Tree-sitter Pascal，預覽後確認。這組範例預期主解析器有 6 張程式卡、3 張資料卡、1 張錯誤卡、8 條關聯。按「卡片關聯」選 PKG_BOOK.RESERVE，核對 BOOK_INVENTORY、RESERVATION、E042 和程式行號。按「解析覆蓋率」切換 Delphi 及 PL/SQL 查看未涵蓋區段。行覆蓋率只說明是否落在可辨識的程式範圍內，不代表所有 SQL 和錯誤都已正確建卡。

官網可下載的四檔範例只有 3 張程式卡、2 張資料卡、1 張錯誤卡和 6 條關聯。內建版另外包含共用元件。

切換「Git 儲存庫」可填主機上的絕對路徑或內部 Git HTTPS、SSH URL 和分支。勿把憑證放在 URL。先在相同帳號完成 Git 驗證。請只選擇允許存取的目的地。清除僅限此次 clone 暫存，原始 Git、結果 ZIP、來源資訊及可能含程式碼的紀錄會保留。請按資料保存規定保管工作區與結果檔。

建卡不需 LLM。從「工作區設定」開啟「設定並測試 LLM」，填入內部 OpenAI 相容的完整 Chat Completions URL、模型名稱、金鑰和選用的 CA 檔。金鑰只在該服務的記憶體內，重啟需重填。送出程式片段前請核對目的地與資料。其他功能請從「工程工具」及「進階模式」進入。

## 版本及資料

安裝版本放在 ~/.local/share/codecards/releases/6.1.0-摘要，入口為 ~/.local/bin/codecards。安裝程式不修改 PATH、登入腳本或系統服務。重裝會驗證相同版本，保留舊版資料及不同版本的程式。如要切回先前發行版，請先停止服務並使用當時的安裝包和相容的資料備份。解除安裝時可在確認路徑後移除上述命令及不用的版本目錄。請另外管理工作區資料。

完整測試可在解壓後進入 Layer1，執行 `python3 -EsB -X utf8 -m unittest -q`。進階操作請參閱 Layer1/UBUNTU.md、SEMANTIC.md、PILOT.md 及 RETRIEVAL.md。隨附的舊版實驗報告保留各自版本及實測條件。
