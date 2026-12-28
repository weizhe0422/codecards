# CodeCards Studio 4.0.1 操作指南

[安裝首頁](https://weizhe0422.github.io/codecards/) · [團隊工作區示範](https://weizhe0422.github.io/codecards/team.html) · [流程圖](https://weizhe0422.github.io/codecards/flow.html)

第一次使用可直接在 Studio 選「圖書範例」，無須 GitHub 或地端模型。單次分析支援 Delphi / Pascal 和 PL/SQL。需要 C#、文件連結、多人審核或追蹤分支時，請開啟「團隊工作區」。

## 4.0 功能速查

| 我想做什麼 | 在哪裡操作 | 如何核對 |
|---|---|---|
| 沿用舊版分析 | 系統與佇列 → 匯入既有 Studio 分析 | 比對主解析器的卡片與關聯數 |
| 比較版本差異 | 登錄 Git 分支 → 重新索引 → 建卡品質 | 核對 commit、重用檔案和異動清單 |
| 追查錯誤碼 | 工單與卡片 → 搜尋 E042 | 點選觸發方法，再查表名、行號與文件 |
| 找到建卡缺口 | 建卡品質 → 未涵蓋與診斷 | 核對候選行，審查共用規則的誤報 |
| 連結現有手冊 | 文件對應 → 新增或貼上 CSV | 以讀者帳號開啟卡片，確認連結和文件權限 |
| 串接地端模型 | 工作區設定 → 地端模型 | 測試 API，預覽證據後再同意送出 |
| 分析 C# | 登錄 Git 分支 → 建卡品質 | 查看 Roslyn 是否就緒及語法診斷 |

**第一次試用**　先用[團隊示範](https://weizhe0422.github.io/codecards/team.html)選擇錯誤卡，再試著對應範例文件。官網的變更只留在當前分頁。需要保存結果時，請安裝 Studio。

**從 4.0.0 更新**　先停止服務、備份工作區，再按下方的作業系統步驟安裝並重新啟動。4.0.1 沿用原本的卡片與索引。工作台頂部會顯示可用解析器與任務狀態。團隊的工單與卡片頁可用「複製片段」複製卡片顯示的文字，瀏覽器未開放剪貼簿權限時可以手動選取。

**從 2.8.1 升級**　停止舊服務、備份工作區，再安裝 4.0.1。登入後，只有經管理員確認匯入的舊分析會出現在團隊工作區。匯入不會改寫原本的分析結果。

## Ubuntu 安裝與升級

使用一般帳號。Ubuntu 22.04 / 24.04 x86-64 隨附 Python 3.12、SQLite、OpenSSL、Git、.NET 10、Roslyn 以及離線檢索依賴。請準備可執行二進位檔的家目錄、標準 shell、coreutils、tar 和 gzip。生成式模型由內部服務提供。

先停止舊版服務。預設沿用 ~/.codecards-layer1，更新前請備份。若需完全獨立的試用資料夾，請在安裝及後續每次操作前，於該終端機執行以下指令。

```sh
export CODECARDS_HOME="$HOME/.codecards-trial"
```

取得 [main 原始碼 ZIP](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 並解壓縮，在 codecards-main 目錄執行，保留 offline/ 中的安裝腳本、檢查碼和所有分卷。v4.0.1 有 .001 到 .004 四卷，安裝器會核對及合併。若改用完整的 Ubuntu Release ZIP，請核對 SHA-256 後解壓縮至空目錄，在其內執行 sh install.sh 取代第一行。安裝不需 sudo、pip 或外部網路。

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

先停止舊服務並備份工作區。準備 Python 3.9 以上、Git 及 [Mac ZIP](https://github.com/weizhe0422/codecards/releases/download/v4.0.1/CodeCards-4.0.1-Mac.zip)。在下載目錄執行下列命令。

~~~sh
python3 -I CodeCards-4.0.1-Mac.zip
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

Apple Silicon 首次使用外部 Delphi 解析器需 Apple 開發工具及 ARM64 Free Pascal。Intel Mac 可使用內建 Delphi 解析器。C# 另見 [Roslyn 設定](#roslyn)。

## 團隊工作區

用終端顯示的登入碼進入 Studio，再按「團隊工作區」。其他成員請用自己的本機帳號登入 `/hub`。工作區預設使用 `http://127.0.0.1:8867/hub`，埠號以啟動時顯示為準。私人分析不會自動分享。

### 匯入快照或登錄分支

| 項目 | 匯入既有 Studio 分析 | 登錄 Git 分支 |
|---|---|---|
| 入口 | 系統與佇列 → 匯入既有 Studio 分析 | 系統與佇列 → 登錄系統 |
| 資料 | 已完成工作的主解析器卡片和關聯 | 系統、站點、Git 位址或本機絕對路徑、分支 |
| 更新 | 固定快照，不接受同步與規則重建 | 可重新索引、批次排程或用 GitLab Push Hook |
| 搜尋 | 沿用原始 UI、SQL 路由與狀態關聯排序 | 使用團隊索引與文件標題，結果可能不同 |
| 建卡品質 | 缺少的獨立候選行指標以「—」表示 | 可查看解析器比較、候選缺口、版本異動 |

匯入會複製完整 `layer1.json` 到團隊資料庫，所有帳號可讀取卡片與程式片段。不要匯入不適合共用的專案。要看次要解析器的結果，請回原工作。

登錄分支後，服務暫時淺層 clone，只讀取 Git 物件，不 checkout 或執行專案。正常結束清除暫存。再次同步時依 blob、路徑、解析器與規則重用結果，重新建立關聯。失敗保留上一版。單檔限 8 MiB，單次需解析的檔案共限 256 MiB。支援 UTF-8，解碼失敗會嘗試 CP950。

### 從 E042 查到文件

1. 在「工單與卡片」選擇圖書預約系統與版本，搜尋 `E042`。選取關聯的 `PKG_BOOK.RESERVE`，查看庫存判斷與 `BOOK_INVENTORY`。
2. 在最新版本的卡片按「＋ 對應文件」，填入標題及網址。要對應整個系統，在「文件對應」新增一筆並留空卡片 ID。
3. 若已有清單，在「文件對應」展開批次匯入並貼上 UTF-8 CSV 文字。可先下載[對應表範例](https://weizhe0422.github.io/codecards/document-links.csv)。請換成自己的文件網址和卡面上的 24 字元 ID。勿使用公開示範中的 ID 代替本機 ID。

~~~csv
title,url,card_id
預約作業說明,https://docs.example.org/reserve,
~~~

欄位順序固定，最多 1,000 筆，整個請求上限 1 MiB。有一列無效會取消整批。同系統、同卡片和網址會更新標題。只接受 HTTP(S) 網址，不要放入帳密、簽名網址或金鑰。CodeCards 不抓取文件，實際閱讀權限由文件網站控管。卡片改名或移除後，請解除舊對應並重新指定。

### 工單回歸與模型問答

查詢後由審核者或編輯者在目標卡片按「設為此工單正解」，再按「測試 Top 5」。每個查詢保留一張正解。請另留一批未參與調整的工單驗收。

管理員可在最新版本、不限卡片類別的搜尋結果按「預覽地端 LLM 提問」。檢查端點、模型、問題、commit、前五張卡片片段與直接對應的文件標題，確認後才會送出。模型看不到文件內文。系統核對引用 ID，答案是否正確仍需人工檢查。無模型時可直接查卡。

### 建卡品質與共用規則

- 方法、SQL、錯誤以候選行為分母。連結率為至少有一條關聯的卡片占比。人工判正確只計已審卡片。未被候選規則發現的遺漏仍可能存在。
- 查看最近 50 個快照。每版列出前 250 筆異動與前 250 筆缺口，每張卡顯示前 650 字及前 40 條連結。審查結果依內容指紋保留。
- 管理員可把候選呼叫短名核准為 DATA 或 ERROR。啟用、停用會重建所有已登錄分支，請用相同 commit 核對缺口和誤報。跨系統同名函式可能語意不同。
- 17 張已知工單的匯入快照回放有 16 張建出目標方法，Top 1 為 6/17，Top 5 為 7/17。HeidiSQL #1557 在匯入快照排名第一，直接登錄 Git 的本機試跑則未進前五。這組數字不能用於預估新工單表現。

### 本機帳號與權限

| 角色 | 能做什麼 |
|---|---|
| 讀者 | 查詢所有系統、卡片、關聯與文件對應 |
| 審核者 | 另可判定卡片正誤、標註工單正解 |
| 編輯者 | 另可管理文件對應、同步已登錄分支 |
| 管理員 | 使用 Studio 登入碼，另可管理帳號、專案、規則、Webhook 和模型問答 |

管理員在「帳號權限」建立帳號，立即複製只顯示一次的登入金鑰，透過安全管道交付。成員用獨立瀏覽器設定檔開啟 `/hub`，登入有效 8 小時，撤銷帳號會終止其存取權。請勿分享管理員登入碼或已登入的瀏覽器。不同系統間沒有獨立讀取權限。

團隊資料位於工作區 `runs/team.sqlite`，包含程式片段、文件網址、工單查詢及審查紀錄。快照會持續累積。停止服務再備份整個工作區，請監控磁碟空間。

### GitLab Push Hook

服務只綁定 127.0.0.1。管理員在「系統與佇列」選擇已登錄分支，產生此系統的金鑰。遠端 GitLab 需要由受控轉送服務只轉送指定的 `POST /api/gitlab/系統編號`，使用本機 Host，保留 `X-Gitlab-Token`、`X-Gitlab-Event`（Push Hook）和 `X-Gitlab-Event-UUID`。相同識別碼不重複排程。工作執行時讀取該分支最新狀態。請勿直接公開整套 Studio。內網部署仍需自行配置 TLS、網路存取控管和反向代理。

## Roslyn

Ubuntu x86-64 套件內含 .NET 10 與 Roslyn。在「團隊工作區」登錄 C# 專案後，可於「建卡品質」查看 Roslyn 狀態。只讀取語法樹，不編譯目標專案或載入 .NET Framework 4.7 相依。方法、屬性、路由標註、事件及呼叫為靜態線索。動態 SQL、多載及條件編譯仍可能誤判。

Mac 可在原始碼根目錄用 .NET 10 SDK 建置，Intel 改為 `osx-x64`。每次啟動前須在相同終端設定路徑。

~~~sh
dotnet publish tools/roslyn -c Release -r osx-arm64 --self-contained true -o "$HOME/cc-roslyn"
export CODECARDS_ROSLYN="$HOME/cc-roslyn/CodeCards.Roslyn"
~/.local/bin/codecards start
~~~

## 地端 LLM 驗證

在「工作區設定 → 地端模型 → 設定並測試 LLM」輸入內網 OpenAI 相容的完整 Chat Completions URL、模型 ID，選擇 A 或 B，填入金鑰本身。只輸入值，不要附標頭。兩種方式擇一，不會自動改用另一種重試。

- A（預設）送出 `Authorization: Bearer <token>`。
- B 送出 `api-key: <token>`。
- 若端點不用驗證，可留空。請優先使用 HTTPS，可填入主機上的 CA 檔案絕對路徑。測試只送 JSON 格式檢查，不送程式碼。通過後重新載入已開啟的分析頁面。
- 補卡、語意卡、規則庫和工單擴詞共用設定。金鑰只在服務記憶體，重啟服務或更換驗證方式、URL、HTTP 選項或 CA 後需重填。選擇不沿用金鑰並留空儲存即可清除。
- 公用 SQL 元件探索使用獨立的環境設定，`CODECARDS_AUTH_MODE` 可為 `bearer` 或 `api-key`，金鑰由 `CODECARDS_KEY` 提供。請參閱 Layer1/DISCOVERY.md。

## 無桌面的 Ubuntu

若網路政策允許 SSH 轉送，先在 Ubuntu 主機啟動服務。

```sh
~/.local/bin/codecards start --no-browser --port 8867
```

接著在工作站開啟另一個終端機，將 user 和 ubuntu-host 改成實際帳號及主機。

```sh
ssh -N -L 127.0.0.1:8867:127.0.0.1:8867 user@ubuntu-host
```

工作站以瀏覽器開啟 http://127.0.0.1:8867/ 並輸入登入碼。分支路徑、Git 憑證及 CA 憑證均以 Ubuntu 主機為準。

## Studio 單次分析

先選「圖書範例」，依序勾選 CodeCards、DelphiAST、Tree-sitter Pascal，預覽後確認。這組範例預期主解析器有 6 張程式卡、3 張資料卡、1 張錯誤卡、8 條關聯。按「卡片關聯」選 PKG_BOOK.RESERVE，核對 BOOK_INVENTORY、RESERVATION、E042 和程式行號。按「解析覆蓋率」切換 Delphi 及 PL/SQL 查看未涵蓋區段。行覆蓋率只說明是否落在可辨識的程式範圍內，不代表所有 SQL 和錯誤都已正確建卡。

官網可下載的四檔範例只有 3 張程式卡、2 張資料卡、1 張錯誤卡和 6 條關聯。內建版另外包含共用元件。

切換「Git 儲存庫」可填主機上的絕對路徑或內部 Git HTTPS、SSH URL 和分支。勿把憑證放在 URL。先在相同帳號完成 Git 驗證。請只選擇允許存取的目的地。清除僅限此次 clone 暫存，原始 Git、結果 ZIP、來源資訊及可能含程式碼的紀錄會保留。請按資料保存規定保管工作區與結果檔。

建卡不需 LLM。從「工作區設定」開啟「設定並測試 LLM」，填入內部 OpenAI 相容的完整 Chat Completions URL、模型名稱、金鑰和選用的 CA 檔。金鑰只在該服務的記憶體內，重啟需重填。送出程式片段前請核對目的地與資料。其他功能請從「工程工具」及「進階模式」進入。

## 版本及資料

安裝版本放在 ~/.local/share/codecards/releases/4.0.1-摘要，入口為 ~/.local/bin/codecards。安裝程式不修改 PATH、登入腳本或系統服務。重裝會驗證相同版本，保留舊版資料及不同版本的程式。如要切回先前發行版，請先停止服務並使用當時的安裝包和相容的資料備份。解除安裝時可在確認路徑後移除上述命令及不用的版本目錄。請另外管理工作區資料。

完整測試可在解壓後進入 Layer1，執行 `python3 -EsB -X utf8 -m unittest -q`。進階操作請參閱 Layer1/UBUNTU.md、SEMANTIC.md、PILOT.md 及 RETRIEVAL.md。隨附的舊版實驗報告保留各自版本及實測條件。


## 原始碼建置與回放

從原始碼的 `Layer1` 目錄執行 `python3 -B validate_team.py`，以固定的 17 張歷史工單及修復前快照重測匯入後的搜尋。限有可執行 Tree-sitter Pascal 的 Linux x86-64。這是回歸集，不能當成新盲測。

建置者可在準備好 vendor/runtime.tar.gz 後執行 bash tools/add_roslyn.sh 再封裝 Ubuntu。此步驟需 Linux x64、.NET 10 SDK 與建置端網路。執行端不需下載套件。 .NET 和 Roslyn 隨附授權與第三方聲明放在 .runtime/roslyn。原始碼見 https://github.com/dotnet/runtime 與 https://github.com/dotnet/roslyn 。
