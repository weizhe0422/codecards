# CodeCards 2.6｜Parser Studio

新版請先看 INSTALL.md。以下保留歷版功能說明。進階建卡入口在工作台的「進階模式」，工單與模型工具在「工程工具」。開啟服務後請輸入終端顯示的登入碼。

請先閱讀 SEMANTIC.md。首頁新增「語意卡工作台」。不需模型即可建立三種卡片的靜態線索。要看六張卡片的模擬草稿及 17 題回歸結果，可直接用瀏覽器開啟 sem/demo.html。

2.4 新增選用的離線神經檢索、工程師回饋和跨專案盲測。神經檢索操作請見 PILOT.md。CPU 模型包限 Linux x86-64、CPython 3.12、glibc 2.34 以上及 libseccomp.so.2。原 2.3 搜尋仍為預設。

首頁新增「工單找程式」。使用已完成的建卡工作搜尋方法，搭配選用的地端模型。操作和 11 張工單實測見 RETRIEVAL.md。執行 sh Start-Ubuntu.sh --retrieve-test 即可離線重跑 Tree-sitter。

新增「工單案例庫」。請見 ISSUE_BENCH.md 或執行 sh Start-Ubuntu.sh --issue-bench 重建六個案例。舊的單張 #1557 測試仍保留。

本版可在首頁開啟「#1557 回歸實測」，切換兩個提交。以 sh Start-Ubuntu.sh --issue-1557 重新建卡及驗證。實測方法、結果、規格變更與限制見 ISSUE_1557.md。

先開啟 sample/Cards.html 體驗新版卡片工作台。由錯誤碼反查程式與資料、內建核對流程及紀錄保存方式請見 CARD_DESK.md。

新增 Parser Pattern Library。先讀 PATTERN_LIBRARY.md，或用 sh Start-Ubuntu.sh --practice 建立獨立的練習環境。
Ubuntu 使用者請先讀 UBUNTU.md。執行 sh Start-Ubuntu.sh，進入「地端 LLM 設定與補卡」。

Git 分析新增原始碼建卡覆蓋率。請先讀 COVERAGE.md，重新執行 Git 分析後按「開啟 Parser 報告」。舊版已保留的報告不會自動重算。

請先看 PARSER.md，內含單套與多套操作、建置符號、實測限制及離線安裝說明。主畫面 Git 分析預設採自製版，請自行選擇。以下為沿用的卡片功能。

## CodeCards 1.5｜從程式碼建立卡片

先開啟 sample/Cards.html 可離線閱讀基礎範例。要操作 Git 請依下方步驟啟動。切分規則、欄位、識別碼、關聯與驗收請看 CARD_SPEC.md。

「Git 分析」預設勾選「只建立卡片」。保留建立卡片所需的 SQL 追蹤、規則與證據，跳過 SQL-Flow.html 與 impact.json。新工作可直接下載卡片 HTML 或 JSON。卡片交換用 layer1.json 與 layer1.schema.json，舊版相容結果為 cards.json。既有工作仍可查看，需重掃才有新欄位。先關閉舊服務，解壓至另一個目錄後啟動。若透過 API 自動建卡，傳入 cards_only=true，未傳此值沿用舊版輸出。舊功能入口保留。

適合工程師在私有網路的個人電腦上使用。支援 Delphi 7 文字 DFM、PAS 與部分 Oracle PL/SQL。需要 Python 3.9 以上和 Git，標準函式庫即可。不需 pip、Node、Oracle Client 或外部模型。請先解壓所有檔案。

## 啟動

- Windows 雙擊 Start-Windows.bat。命令列亦可執行 py -3 -X utf8 app.py。
- macOS 或 Linux 在 Layer1 目錄執行 python3 -X utf8 app.py。也可使用 sh Start.command。
- 服務只監聽 127.0.0.1 的動態連接埠，啟動後自動開啟瀏覽器。若沒有自動開啟，請複製終端機顯示的網址。請保留終端機，結束時按 Ctrl+C。直接點開 index.html 無法操作 Git。
- 可自行指定位置，例如 python3 app.py --data ./local-data --port 8765 --no-browser。請使用本人可讀寫的獨立目錄。此版本為單機、單使用者、一次一個分析工作，無多人權限管理，不適合公開架站。

## 一分鐘試跑

1. 按「圖書範例」。工具在工作目錄建立小型 Git Repo，提交模擬原始碼到 demo/main，再透過相同的 Clone 和解析流程執行。示範固定使用 patterns.example.json，會遵照自動清理選項。
2. 預期 6 張程式卡、3 張資料卡、1 張錯誤卡、8 條卡片關聯。鍵入 E042，可查看拋錯條件，按 PKG_BOOK.RESERVE 追查關聯。
3. 搜尋 TInventory.Load，查看 Bridge.Query 的第 2 個參數如何經字串串接，形成查詢 BOOK_INVENTORY 的 SQL。TInventory.Save 用第 1 個參數更新資料。此處與 PL/SQL 的同名表保留兩份暫存引用，尚未取得實體對照。
4. OtherDB.Fetch 會出現在待確認清單。動態表名會留在解析缺口。範例元件與服務皆為假設，未存取真正的中介服務。
5. 取消勾選「完成後自動刪除 Clone 暫存資料夾」再試一次，按分析紀錄的「清理暫存」並確認。檢查原結果仍可開啟與下載。

## 自己的 Repo

輸入 HTTPS Clone 網址、SSH Clone 網址（如 git@host:group/app.git 或 ssh://git@host:2222/group/app.git），或本機 Git Repo 絕對路徑。填實際分支，例如 main 或 release/site-a，不填 origin/ 前綴或 Tag。若正式環境需要 VPN、SSH Agent、自訂 CA 或 Git 憑證管理員，請先在同一帳號的終端機完成 Git 存取設定。介面不收密碼、Token，也不會互動式登入。不要把憑證貼入 URL。僅選用你有權分析、可信任的儲存庫。

進階選項的系統名稱預設取 Repo 名稱。跨系統比較時請填唯一的系統名稱。Site 和環境僅為標記，Git Commit 不證明現場部署版本。Delphi 資料庫呼叫元件處理固定程序名稱位於第一個參數的情況。若參數是 SQL 文字，改用 SQL 中介服務規則，同一方法不能同時定義兩種規則。

分析流程採單一分支、深度 1、無工作樹的 Clone。比對 HEAD 和遠端分支，再用 Git 批次讀取該 Commit 的一般檔案。未提交檔案、符號連結、子模組內容與 Git LFS 外部物件不會展開。未執行專案建置或 SQL。Git 命令逾時上限 15 分鐘，解析程序上限 60 分鐘。大型 Repo 的記憶體與暫存容量仍需實測。若該分支只含 C# 而無 Delphi 或 PL/SQL，這版無法產生 C# 卡片。

## 儲存與清理

預設路徑為使用者家目錄下的 .codecards-layer1/runs/工作ID。Windows 位於 %USERPROFILE% 下。介面底部列出實際路徑。

- work/clone 只含本次 Git 複本。預設自動刪除。取消勾選只會保留成功工作的 Clone，失敗工作仍自動嘗試清理。
- work/stage 是解析索引，壓縮結果後一律嘗試移除。清理功能以工作 ID 和建立時標記確認範圍，不能指定任意刪除路徑。若檔案被占用，介面會提示重試。程式意外停止後，下次啟動會檢查中斷工作。
- result.zip 內含 Cards.html、layer1.json、layer1.schema.json、cards.json、cards.sqlite、summary.json、observations.json。取消「只建立卡片」會額外輸出 impact.json 和 SQL-Flow.html，均保存在本機。status.json 為歷史紀錄。結果檔含程式片段、SQL 及中介服務名稱，請依原始碼權限保管。若也要移除舊成果，先備份所需的 ZIP，關閉服務後再自行管理對應的工作目錄。
- 工作記錄的暫存空間為成功保留的檔案大小合計，不含進行中工作的即時用量。

## 規則與驗證

請閱讀 PATTERNS.md。沒有設定 SQL 規則時，工具仍會收集可還原 SQL 的呼叫候選，不會自動認定呼叫方法會存取 DB。可匯入或匯出規則。預設不呼叫 LLM。若要預覽並送出地端分析，請依 DISCOVERY.md 設定。執行 python -m unittest -v 可跑本機測試。ENGINE.md 為底層引擎的命令列說明，內含較小的基礎範例，與介面的擴充範例分開。
