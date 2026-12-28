# CodeCards Studio 4.0.0

## 4.0 團隊工作區

1. 以 codecards start 啟動，使用終端顯示的 Studio 登入碼進入主頁，按「團隊工作區」。原私人分析和團隊索引分開保存。如需沿用舊卡片，可在「系統與佇列」選取已完成的工作，確認將主解析器快照匯入團隊。工作區資料庫會保留一份完整的 layer1.json 以供原版混合搜尋，匯入後所有本機團隊帳號均可查看卡片。匯入快照優先比對卡片名和文件標題，保留主解析器的 UI、SQL 與狀態關聯排序，並以程式文字補足結果。匯入快照不做 Git 同步，缺少獨立候選行統計的指標以破折號顯示。團隊資料位於工作區 runs/team.sqlite。請先停止服務再備份整個工作區，連同資料庫一起保護。索引包含程式片段、路徑、文件網址與人工標註。快照持續累積，請監控磁碟。
2. 在「系統與佇列」登錄系統、站點、Git 位址或絕對路徑及分支。每次同步暫存淺層 clone，不執行專案或 checkout，正常結束清除暫存。依 Git blob、路徑、解析器與規則重用已解析檔案，全量重算關聯。失敗保留上一版，可按「重新索引」。單檔 8 MiB、單次需解析的總量 256 MiB 以內。支援 UTF-8 與 CP950。
3. 「工單與卡片」輸入一段錯誤碼或識別字，查詢所選系統。搜尋合併詞彙、文件標題、原有混合檢索與狀態追蹤，再擴展一層呼叫或資料關係。可點擊關聯逐張追查。輸入查詢後按「設為此工單正解」，再按「測試 Top 5」檢驗已標註的查詢。每個查詢保留一張正解，測試集獨立於舊版固定基準。請保留另外一批盲測工單。
4. 文件只用人工對應，不連線抓取。按卡片「＋ 對應文件」填入標題和網址，或在「文件對應」貼入 UTF-8 CSV。欄位順序如下，卡片 ID 可從卡面複製，留白對應整個系統。限 1,000 筆、請求 1 MiB 以內。有一列無效則全部取消。不得加入網址密碼、臨時簽名或金鑰。卡片移除或改名時請解除舊對應並重新指定。

~~~csv
title,url,card_id
預約操作說明,https://docs.example.org/reserve,
~~~

5. 管理員先在 Studio 設定地端模型，再查詢最新版本，按「預覽地端 LLM 提問」。僅在確認後將問題、commit、前五張卡片證據與直接對應的文件標題送至所選端點。檢查引用 ID 是否存在不代表內容正確，請回到原始碼與文件複核。無模型可直接使用本機搜尋。
6. 「建卡品質」分別檢視方法、SQL、錯誤候選行與連結率。前三者分母為規則找到的候選行及已識別宣告，連結率為至少一條關聯的卡片占比。人工判正確只算已審卡片。顯示最近 50 個快照，異動與缺口各列前 250 筆。檢索保留每段方法前 32,000 字。每張卡片顯示前 650 字及前 40 條連結。審查結果按內容指紋保存。新增或移除共用規則前後，請用相同 Git commit 比較缺口與誤報。規則跨系統依呼叫短名匹配，無法辨別所有同名物件。
7. Ubuntu 包含獨立 .NET 10 與 Roslyn。C# 只做語法樹分析（方法、屬性、路由標註、事件、呼叫），不需載入 .NET Framework 4.7 或編譯目標專案。Mac 可在原始碼根目錄使用 .NET 10 SDK 執行 dotnet publish tools/roslyn -c Release -r osx-arm64 --self-contained true -o "$HOME/cc-roslyn"，Intel 請改用 osx-x64。啟動前匯出 CODECARDS_ROSLYN="$HOME/cc-roslyn/CodeCards.Roslyn"。未安裝時會標示缺口。PL/SQL、SQL 與錯誤採文字規則，動態字串、跨行、註解、條件編譯與多載均可能誤判。要追蹤跨函式 SQL 來源及進行深度比較，仍請使用原本的單次分析。
8. 「帳號權限」建立本機帳號後立即複製一次顯示的金鑰。其他成員用獨立瀏覽器設定檔開啟同一服務的 /hub，輸入帳號與金鑰。請勿分享 Studio 的管理員登入碼或登入後的瀏覽器。讀者可看所有系統，審核者可另標註正誤及工單，編輯者可再維護文件與同步。只有管理員可建立帳號、登錄專案、核准規則和呼叫模型。登入有效 8 小時，帳號撤銷後立即失效。全工作區共用信任範圍，沒有按系統隔離。請使用預設 CLI 啟動方式。
9. 服務僅綁定 127.0.0.1。GitLab 需受控轉送至畫面所列 POST /api/gitlab/系統編號，保留 X-Gitlab-Token、X-Gitlab-Event（Push Hook）、X-Gitlab-Event-UUID，轉送端使用本機 Host。接受已登錄分支，重複識別碼不排程，索引執行時的分支最新狀態。請只轉送特定 hook，不可直接公開整個 Studio。內網共用部署仍需 TLS、存取管制、反向代理與現場驗收。

原始碼目錄下可在 Layer1 執行 python3 -B validate_team.py，以固定的 17 張歷史工單及修復前快照重測匯入後的搜尋。限有可執行 Tree-sitter Pascal 的 Linux x86-64。這是回歸集，不能當成新盲測。

建置者可在準備好 vendor/runtime.tar.gz 後執行 bash tools/add_roslyn.sh 再封裝 Ubuntu。此步驟需 Linux x64、.NET 10 SDK 與建置端網路。執行端不需下載。.NET 和 Roslyn 隨附授權與第三方聲明放在 .runtime/roslyn。原始碼見 https://github.com/dotnet/runtime 與 https://github.com/dotnet/roslyn 。



4.0.0 新增 api-key 驗證並沿用 Ubuntu 獨立執行環境。詳見 Layer1/FLOWMAP.md。Mac 版使用 CodeCards-4.0.0-Mac.zip，Apple Silicon 可沿用通過校驗的原生解析器。以下示範 Ubuntu。
適合 Ubuntu 封閉網路的個人工作台。沿用 Synedria 的個人安裝、Console 四步設定及 Studio 操作方式。支援 Delphi 與 PL/SQL 建卡，不需安裝 Synedria 或啟動 Parser Agent。

## 初次使用

使用一般帳號。Ubuntu 22.04 / 24.04 x86-64 隨附 Python 3.12、SQLite、OpenSSL、Git 以及離線檢索依賴。請準備可執行二進位檔的家目錄、標準 shell、coreutils、tar 和 gzip。生成式模型由內部服務提供。

先停止舊版服務。預設沿用 ~/.codecards-layer1，更新前請備份。若需完全獨立的試用資料夾，請在安裝及後續每次操作前，於該終端機執行以下指令。

```sh
export CODECARDS_HOME="$HOME/.codecards-trial"
```

取得 main 原始碼 ZIP 並解壓縮，在 codecards-main 目錄執行，安裝器會核對及合併所有分檔。若改用完整的 Ubuntu Release ZIP，請核對 SHA-256 後解壓縮至空目錄，在其內執行 sh install.sh 取代第一行。安裝不需 sudo、pip 或外部網路。

~~~sh
sh offline/install.sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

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

## 第一次建卡

先選「圖書範例」，依序勾選 CodeCards、DelphiAST、Tree-sitter Pascal，預覽後確認。這組範例預期主解析器有 6 張程式卡、3 張資料卡、1 張錯誤卡、8 條關聯。按「卡片關聯」選 PKG_BOOK.RESERVE，核對 BOOK_INVENTORY、RESERVATION、E042 和程式行號。按「解析覆蓋率」切換 Delphi 及 PL/SQL 查看未涵蓋區段。行覆蓋率只說明是否落在可辨識的程式範圍內，不代表所有 SQL 和錯誤都已正確建卡。

切換「Git 儲存庫」可填主機上的絕對路徑或內部 Git HTTPS、SSH URL 和分支。勿把憑證放在 URL。先在相同帳號完成 Git 驗證。請只選擇允許存取的目的地。清除僅限此次 clone 暫存，原始 Git、結果 ZIP、來源資訊及可能含程式碼的紀錄會保留。請按資料保存規定保管工作區與結果檔。

建卡不需 LLM。從「工作區設定」開啟「設定並測試 LLM」，填入內部 OpenAI 相容的完整 Chat Completions URL、模型名稱、金鑰和選用的 CA 檔。金鑰只在該服務的記憶體內，重啟需重填。送出程式片段前請核對目的地與資料。其他功能請從「工程工具」及「進階模式」進入。

## 版本及資料

安裝版本放在 ~/.local/share/codecards/releases/4.0.0-摘要，入口為 ~/.local/bin/codecards。安裝程式不修改 PATH、登入腳本或系統服務。重裝會驗證相同版本，保留舊版資料及不同版本的程式。如要切回先前發行版，請先停止服務並使用當時的安裝包和相容的資料備份。解除安裝時可在確認路徑後移除上述命令及不用的版本目錄。請另外管理工作區資料。

完整測試可在解壓後進入 Layer1，執行 `python3 -EsB -X utf8 -m unittest -q`。進階操作請參閱 Layer1/UBUNTU.md、SEMANTIC.md、PILOT.md 及 RETRIEVAL.md。隨附的舊版實驗報告保留各自版本及實測條件。
