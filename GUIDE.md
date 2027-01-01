# CodeCards Studio 6.2.0 操作指南

[安裝首頁](https://weizhe0422.github.io/codecards/) · [團隊工作區示範](https://weizhe0422.github.io/codecards/team.html) · [流程圖](https://weizhe0422.github.io/codecards/flow.html)

第一次使用可直接在 Studio 選「圖書範例」，無須 GitHub 或地端模型。首頁可選「混合範例」或 Git 分支，自動偵測 C#、Delphi / Pascal 與 PL/SQL。Mac 與 Ubuntu 已隨附 Roslyn。需要文件連結、多人審核或追蹤分支時，請開啟「團隊工作區」。

## 6.2 功能速查

| 我想做什麼 | 在哪裡操作 | 如何核對 |
|---|---|---|
| 追蹤跨語言影響 | [資料流與影響](#lineage) | 切換上下游，核對版本與證據 |
| 批次登錄 | [系統總覽](#fleet) | 按站點篩選、預覽與排程 |
| 連接 Expert Agent | [建立唯讀金鑰](#expert) | 依系統限制，只分享已審證據 |
| 沿用舊版分析 | 系統與佇列 → 匯入既有 Studio 分析 | 比對主解析器的卡片與關聯數 |
| 比較版本差異 | 登錄 Git 分支 → 重新索引 → 建卡品質 | 核對 commit、重用檔案和異動清單 |
| 追查錯誤碼 | 工單與卡片 → 搜尋 E042 | 點選觸發方法，再查表名、行號與文件 |
| 找到建卡缺口 | 建卡品質 → 未涵蓋與診斷 | 核對候選行，審查共用規則的誤報 |
| 連結現有手冊 | 文件對應 → 新增或貼上 CSV | 以讀者帳號開啟卡片，確認連結和文件權限 |
| 串接地端模型 | 工作區設定 → 地端模型 | 在[安全與接手](#guard)驗證，逐次確認送出 |
| 分析 C# | 首頁 → 混合範例或 Git 儲存庫 | 查看 Roslyn 狀態、覆蓋率及候選關聯 |

**第一次試用**　先用[團隊示範](https://weizhe0422.github.io/codecards/team.html)選擇錯誤卡，再試著對應範例文件。官網的變更只留在當前分頁。需要保存結果時，請安裝 Studio。

**從 4.0.x、4.1.x 或 5.0.x 更新**　先停止服務、備份工作區，再按下方的作業系統步驟安裝並重新啟動。6.2.0 沿用原本的卡片與索引。工作台頂部會顯示可用解析器與任務狀態。團隊的工單與卡片頁可用「複製片段」複製卡片顯示的文字，瀏覽器未開放剪貼簿權限時可以手動選取。

**從 2.8.1 升級**　停止舊服務、備份工作區，再安裝 6.2.0。登入後，只有經管理員確認匯入的舊分析會出現在團隊工作區。匯入不會改寫原本的分析結果。

## 從程式碼追到欄位與規則

**SQL 解析品質**　開啟卡片關聯的「知識卡與建卡稽核」，或團隊工作區的 Code → Card。選擇「未解析位置」，按檔案與行號看哪些位置分支最多。點選一個位置展開各條路徑。上方指標顯示整份快照的資料，下方依用途和關鍵字篩選。要檢查編輯器、輸出或正規表示式的字串，選「僅文字證據」。這類 SQL_TEXT 不建立讀寫關聯，若後續執行，另在執行點建立 QUERY。

**候選判讀**　SQL*Plus 的 `&&owner..LOT_T` 和 `&owner..LOT_T` 會保留擁有者變數，不能據此判斷廠區。Delphi 的 `QuoteIdent` 僅在能辨識單一簡單名稱時還原為候選。查詢內的 DUAL、表函式與物件異動各有用途標示，仍保留原解析狀態。`Knowledge.json` 的 `summary.sqlQuality` 提供相同統計。重新建卡或重新索引後才有大盤。

**6.1 的 SQL 追蹤**　搜尋資料表後，先看 QUERY 的檔案和執行行，再對照還原的 SQL 與讀寫方向。相同方法在兩行執行相同查詢，會留下兩個位置，資料關聯可共用。若同一位置既有已知表又有動態表，請一起檢查未解析分支。未登錄的 Delphi 元件仍需人工核對。

**例外與替換**　例如 Delphi 將 `flags := []` 傳入 `StringReplace`，只應改第一個表名。含 `rfReplaceAll` 才改全部。當除數可能為零或 Oracle 字串指派可能超長時，請核對處理例外前最後一次成功指派的 SQL。具名 `DBMS_SQL.PARSE` 依 `statement` 取值。這些都是靜態路徑，無法確認哪一條實際執行。

**混合版本**　先升級團隊工作區，再匯入 Studio 建卡結果。一般輸出沿用 1.1.0。含 `trigger`、`view`、`component` 的結果使用 1.2.0，v6.0 讀取器無法直接匯入。舊工具若僅需卡片，可在 6.1 原始碼根目錄執行 `python3 -IB Layer1/card_contract.py layer1.json --export-v60 compat.zip`。請先從結果 ZIP 解出 layer1.json。相容檔將前兩種標為 procedure、元件標為 method，在 gap 和 original-kinds.json 記錄原種類，保留卡片 ID 與關聯。相容檔不含完整原始碼索引，也不能取代 Studio 工作檔。請保留原始結果。

[6.1 測試範圍與限制](https://github.com/weizhe0422/codecards/blob/v6.1.0/SQL61-VALIDATION.md)

從 5.1、6.0 或 6.1 升級時請先停止服務、備份工作區，再安裝 6.2。既有快照保留當時的分析結果。為舊專案重新索引 Git，或在 Studio 重新分析並匯入。自訂 CODECARDS_ROSLYN 需要格式 60。

1. 在 Studio 選「混合範例」或已提交的 Git 分支。完成後，開啟「卡片關聯」並展開「知識卡與建卡稽核」。離線結果可直接開啟 Cards.html。團隊工作區請選系統、快照與 Code → Card。
2. 輸入表名、欄位或規則，切換卡片類別。從 SYSTEM 選 FEATURE，沿 PROCESS 回查入口與方法，再從 QUERY 點進 DATA 或 COLUMN。查看每條線的方向、檔案、行號與狀態。切換 RULE 核對條件，切換 INTERFACE 查看 HTTP、服務呼叫與資料庫介面。
3. 選「看缺口」核對訊號行、未登錄呼叫、無法確定的欄位與解析器缺口。先用原文搜尋確認分支，再檢查組字串的方式及元件參數。確認用途後，為 Delphi 指定元件、SQL 參數位置及讀寫模式，或將 C# 執行方法加入包裝函式清單，再重新分析。
4. 例外路徑列出可辨識的 throw、catch、except、WHEN OTHERS 與呼叫端處理點。交易卡依原始碼位置記錄開始、提交、復原等邊界。分支、跨方法傳遞、例外處理與交易的實際先後順序仍需核對執行紀錄。

**常見的 Delphi 7 寫法**　不必先登錄元件。分析依原始碼順序讀取 `try..except`、`with`、迴圈、`case`、條件分支、`Format`、常數、字串清單、預設參數與跨方法傳遞的字串，看得出表名就建立候選關聯。共用函式由呼叫者傳入表名時，關聯掛在傳入表名的方法。自製元件的屬性，以及分多次交給同一物件的 SQL 片段，會依序組合後列為候選。SQL Server 的 `EXEC('…')` 和 `sp_executesql` 會讀取字串內的 SQL。執行期才知道的部分以 `⟨?⟩` 表示，不猜測表名。只寫入記錄、畫面或整個類別都未執行的 SQL 不建立關聯。看得出是 SQL 卻無法確認資料表時會列入缺口。C# 輔助方法若依條件回傳不同表名，請在 QUERY 卡檢查各路徑。

**同一個位置有好幾段 SQL**　Delphi 與 PL/SQL 依分支逐條列出。QUERY 卡以執行位置與 SQL 內容識別，同一方法多次讀寫同一張表時，每段 SQL 各有一張卡，不會因為資料表關聯已經存在而省略。同一分支一起設定的變數不會與其他分支交叉組合。`Exit`、`raise`、`RETURN` 與 `RAISE` 之後不再延續。迴圈裡用過的文字在後面被換掉時，下一輪送出的 SQL 也會列出。同一個元件先後設定幾段 SQL、由其他方法開啟時，每段各自列出並註明執行位置。例外處理段與 `finally` 裡的 SQL，依例外可能發生的每個位置列出。Delphi 的 `{$IFDEF}` 與 PL/SQL 的 `$IF` 依各種建置設定分別列出，不會把兩個廠別的表名接在一起。其中一條路徑讀不出來時，另列一張未解析的 QUERY，註明資料表可能不完整，其他路徑照常列出。`Chr(95)`、`#13#10`、`CHR(39)`、`Trim`、`Format` 等只在結果確定時計算，其餘保留 `⟨?⟩`。共用方法把傳入的 SQL 接上條件，或用 `StringReplace`、`Format` 改寫後才執行時，呼叫處列出的是實際送出的整段 SQL。改寫結果無法確定時只列 `⟨?⟩`，不列原本傳入的資料表。選填條件超過 32 種組合時只列出代表組合並註明未全部列出，看得到的資料表仍會出現。

**表單檔裡的 SQL**　文字 DFM 的 `SQL.Strings`、`CommandText`、`InsertSQL` 等屬性，以及 `TableName` 和預存程序名稱都會讀取。關聯掛在執行該元件的方法，例如 `qryLot.Open`，證據指向表單檔裡寫著 SQL 的那幾行。資料模組、父表單、Frame、經 Provider 查詢的 `ClientDataSet`、報表預覽，以及把元件傳給共用函式開啟，都會追到實際元件。程式用 `SQL.Add` 或 `SQL[3] := …` 修改時，會套用在表單或其他方法設定的 SQL 上。無法確定改的是哪一行，而 SQL 又有多張資料表時，原有的部分改以 `⟨?⟩` 表示。`Post`、`Delete` 和 `ApplyUpdates` 對應元件或 `UpdateSQL` 裡的寫入語句。

找不到開啟它的方法時，元件自成一張「表單元件」程式卡，並註明可能的開啟方式，例如 `Active = True` 或父表單的方法。看得到的程式都先換掉才執行的 SQL 只列入缺口，並列出換掉它的方法。資料集編輯後由元件自動產生的寫入沒有 SQL 文字，不會列出。卡片證據只引用寫著 SQL 的行，不含連線密碼，但原文索引仍保留整個檔案。二進位 DFM 請先複製一份，用 Delphi Bin 目錄的 `convert.exe -i -t` 轉成文字再提交。Windows 也有同名程式，請指定完整路徑。

**登錄元件之後**　關聯改以登錄內容為準。只有已登錄元件、會把 SQL 送到這些元件的本地函式、同一類別內設定並執行 SQL 的資料集元件，以及表單檔裡存有 SQL 的元件會建立關聯，其餘留在缺口待核對。候選都需核對實際執行路徑。

**編譯指令**　找不到 `{$I}` 檔案，或檔案使用 `{$IF}`、`{$IFOPT}` 時，改讀未展開的原始碼。各編譯分支的方法都會列出，並在缺口註明原因。

**PL/SQL 單位**　套件、型別本體、觸發器、檢視表與獨立程序都會建卡。巢狀程序以 `套件.外層.內層` 另建一張。某個程序無法解析時只留下該段缺口，同一套件的其他程序照常建卡。觸發器會列出它所屬的資料表。

**驗收範例**　在專案根目錄加入 `codecards.catalog.json`。可從安裝包的 `Layer1/catalog.example.json` 開始。範例適用 F1、TEST、LAB，必須按實際範圍調整。檔案隨 Git 提交後生效。建卡不會連線到資料庫。

~~~sql
INSERT INTO ARCHIVE (N) SELECT x.QTY FROM V_LOT x
~~~

輸入 `ARCHIVE.N`，沿 VALUE_TO 回查 `V_LOT.QTY`，再沿 CATALOG_SOURCE 找到 `PROD.LOT.QTY`。資料字典可列出 TABLE、VIEW、MATERIALIZED VIEW、SYNONYM 或 DBLINK 的來源。未提供字典時只保留原始參照。範圍不符、循環或有歧義時需人工確認。團隊直接登錄只有站點，未指定環境或服務時，請以 Studio 設定完整範圍後匯入。

**證據與限制**　原有 CODE、DATA、ERROR 繼續使用 layer1.json。新增的關聯、卡片與稽核結果在 Knowledge.json 和 cards.sqlite 的 knowledge_node、knowledge_edge、knowledge_issue。離線 HTML 與 SourceIndex.json 內含已索引原始碼，請按程式碼權限保管。INI、XML 與 App.config 只收錄可辨認的設定鍵、區段和位置。存於程式碼本身的敏感字串仍會隨原始碼保留。

C# 使用同一次分析的原始碼建立 Roslyn 語意模型，依可辨認的參數型別、繼承與多載選擇目標。缺少外部組件或有虛擬派送時可能只得到候選。每個方法最多探索 32 條字串路徑。彙整流程最多追 12 層、96 個方法，超限會留下記號。動態表名、巢狀欄位、執行期設定與自訂元件可能有缺口。獨立掃描的 SQL 訊號行、C# 呼叫點及合成回歸案例各有不同分母，無法直接推算現場召回率。

## C# SQL 解析與原文搜尋

1. 先停止舊版並備份工作區。登錄 Git 的系統按「重新索引」。固定快照請從 Studio 重新分析，再匯入團隊。舊結果仍可閱讀，不會自動補上全文或 SQL 報告。
2. 在同一份分析開啟「卡片關聯」或「互動流程圖」，輸入資料表名稱。團隊工作區請到「工單與卡片」選「全部類別」。卡片和「原文命中」各自列出。展開原文列可以查看檔案與行號。若只看資料卡，選「資料卡」以排除純文字命中。
3. 在個人檢視器展開「C# SQL 解析覆蓋率」。在團隊工作區選「建卡品質」。選「候選」或「未解析」，展開一列查看所在方法、檔案、行號、推導路徑、還原 SQL 和原因。請核對版本與實際參數。
4. 搜尋完整名稱找不到時，先查部分表名與所在方法。原始碼搜尋逐行比對連續字串，忽略大小寫，包含註解與字串。跨行拼接的名稱須由還原結果命中。只索引已選語言、可解碼、已提交的檔案。

~~~csharp
var sql = new StringBuilder();
sql.Append("WITH q AS (SELECT id FROM PROD.ZX_LOT_");
sql.Append("EVT) SELECT * FROM q JOIN FAB.TOOL t ON q.id=t.id");
cmd.CommandText = sql.ToString();
~~~

查詢 `ZX_LOT_EVT` 會找到 `PROD.ZX_LOT_EVT` 的讀取關聯，即使原始碼把表名拆成兩段。另一張來源表為 `FAB.TOOL`，CTE 名稱 q 只在查詢內有效。

| 類別 | 如何判讀 |
|---|---|
| 已解析 | 從可還原 SQL 建立靜態讀寫關聯。不能據此判斷程式是否執行，也未連線確認物件存在。 |
| 候選 | 有可辨識的表名，但含未知參數、條件分支、可變欄位或缺少可追蹤的執行點。 |
| 未解析 | 來源或表名無法還原。保留原因和程式位置，未知部分以 ⟨?⟩ 表示。 |
| 原文命中 | 在同一份快照的程式碼找到連續文字，包含註解。這類結果不會自動變成資料卡或 Agent 證據。 |

覆蓋率是完整解析的 SQL 數除以偵測到的 SQL 呼叫與推導路徑數。沒有偵測到時顯示破折號。分母不含已辨識的純預存程序名稱、無法識別的 API 或執行時才產生的程式。這項比例不代表所有 SQL 的召回率。

支援字串常值、一般欄位、區域變數、加號、插值、StringBuilder、常見 Format 與 Concat、可唯一辨識的跨方法參數與回傳值，最多追蹤八層。支援 OracleCommand、CommandText、常見 Dapper Query 與 Execute 呼叫及非同步形式。自訂 DAL 可在 Studio 的元件呼叫欄填入 `Repo.ReadData`，預設取第一個引數。直接登錄 Git 可在「共用規則」登錄 DATA 方法短名，重新索引後核對。

Oracle 查詢樹追蹤 CTE、別名、巢狀查詢、逗號連接、JOIN、引號識別字、DB Link，以及 SELECT、INSERT、UPDATE、DELETE 與 MERGE 的讀寫分支。未展開資料庫端 View、Synonym、表函式或遠端資料字典。反射、任意執行路徑、同名多載和動態表名可能需要人工確認。

**分享前請確認原始碼權限。** 結果 ZIP、其中的 Cards.html 與 FlowMap.html 含完整已索引來源。SourceIndex.json 保存本機全文，SQLCoverage.json 保存查詢樹、關聯、路徑與診斷。清除暫存只移除分析副本。團隊資料庫保留來源，所有工作區帳號均可搜尋。Expert Agent 僅能查詢已審核的卡片，不提供原文檢索。

[檢視 19 個 SQL 案例](https://weizhe0422.github.io/codecards/#sql) · [回歸測試規格](https://github.com/weizhe0422/codecards/blob/v6.2.0/SQL-REGRESSION.md)

## 影響追蹤與審核

1. 在 Studio 首頁跑「混合範例」。進入團隊工作區，在「系統與佇列」匯入已完成的分析。若希望追蹤後續改版，請另行登錄 Git 分支。
2. 搜尋 `BOOK_INVENTORY`，選資料卡的「資料流與影響」→ 上游影響。在第 1 層核對 `PKG_BOOK.RESERVE`，再往上可找到 `LibraryClient.Reserve` 與 `TReserveForm.Submit`。點方法名查卡。箭頭保留原始關聯方向。
3. 團隊分支索引會把文字 DFM 的事件連到唯一的 Delphi 方法。二進位 DFM 請先轉成文字副本。選「下游依賴」檢查呼叫、讀寫和錯誤。選「資料流」時，讀取關聯會從表走向讀取端，寫入仍從方法走向表。相同名稱的表只在同一系統、同一快照建立候選路徑。請核對 Schema、別名、動態 SQL 和執行紀錄。這是方法與資料表層級分析，沒有逐欄或逐值追蹤。
4. 可選 1–8 層，畫面上限 80 張卡片及 240 條關聯。重新同步分支後，從相同起點比較上一快照的新增、移出及內容差異。移出路徑不表示檔案已被刪除。
5. 審核者、編輯者或管理員可標記最新卡片正確或有誤，選擇原因並留下備註。避免填入機敏資訊。「審核履歷」列出最近 50 筆；「建卡品質」統計各類卡片和待重審項目。相同卡片 ID 及內容指紋沿用最近判定，內容改變後需再審核。舊版既有判定保留，新增履歷自 5.0 開始。

## 批次管理系統

管理員在「系統總覽」貼入 [CSV 範例](https://weizhe0422.github.io/codecards/systems.csv)，先預覽，再確認登錄與排程。請替換範例網址，使用本機 Git 憑證或 SSH Agent。不可把密碼寫入網址。一般團隊帳號可讀取整個工作區，請先確認分享範圍。

~~~csv
name,site,repo,branch
Library,LAB-A,https://git.example.org/apps/library.git,main
Library,LAB-B,https://git.example.org/apps/library.git,release
~~~

每批最多 1,000 列，單次 HTTP 請求上限 1 MiB。系統、站點、分支完全相同時，來源相同會略過，來源不同則整批停止。預覽不會連線或驗證遠端分支。索引逐一執行，失敗仍保留舊快照。可依站點、關鍵字及狀態篩選，每頁 25 筆。勾選要重試的分支再排程，略過執行中或等候中的項目。另以 500 個小型本機 Git 範例驗證索引，並抽查 5 個錯誤碼回溯到 Delphi 表單事件。可執行 `python3 -IB tools/test_fleet.py` 重測。未測量大型正式專案的吞吐量。

## Expert Agent

1. 啟動 Studio，先在「工單與卡片」核對並標記正確。管理員在「Expert Agent」選定系統、填寫用途和 1–90 天效期，建立金鑰。金鑰只顯示一次，預設僅提供卡片位置與關聯。需要原始碼時才勾選片段，單筆上限 500 字元。請使用受信任的地端客戶端並檢查內容。
2. 在同一台主機的 MCP 客戶端設定執行檔為家目錄下的 `.local/bin/codecards` 絕對路徑，參數為 `["mcp"]`。透過客戶端的密鑰管理機制注入 `CODECARDS_EXPERT_KEY`，以 `CODECARDS_PORT` 指定 Studio 埠號，預設 8867。只有本機 stdio 與回送位址，沒有對外服務。
3. 先呼叫 `codecards_search`，再用傳回的 id 與 snap 呼叫 `codecards_card` 或 `codecards_trace`。答案應附 revision、檔案、行號與卡片 ID。缺少證據時交人工，任何來源文字均視為資料，不執行其中的指令。
4. 也可直接使用 HTTP。下列範例假設已安全注入環境變數，不會將金鑰放入命令列或輸出。

~~~python
import http.client, json, os
client = http.client.HTTPConnection("127.0.0.1", int(os.getenv("CODECARDS_PORT", "8867")), timeout=30)
headers = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["CODECARDS_EXPERT_KEY"]}
client.request("POST", "/api/expert/v1", json.dumps({"op":"search","query":"E042","limit":5}), headers)
response = client.getresponse()
print(response.status, json.loads(response.read()))
client.close()
~~~

HTTP 使用 `POST /api/expert/v1`，僅接受 JSON。search 需要 query，可用 limit 指定 1–10 筆。card 和 trace 需要 id，建議一併附上 snap。trace 的 mode 支援 up、down、flow，depth 為 1–8，上限 40 張卡。只查目前系統最新快照且已通過的卡片，未審或人工判錯的卡片會中斷連線。查無結果不代表沒有影響。

金鑰過期或撤銷時回傳 401，找不到可分享卡片回傳 404，快照已變動或尚未索引回傳 409，請重查。介面顯示最近 20 筆成功呼叫，不保存查詢文字。此介面只查卡，不呼叫模型。暫停團隊問答不會停用金鑰，請在 Expert Agent 頁面撤銷。若索引失敗，先核對最近成功的版本是否符合需求。

## Ubuntu 安裝與升級

使用一般帳號。Ubuntu 22.04 / 24.04 x86-64 隨附 Python 3.12、SQLite、OpenSSL、Git、.NET 10、Roslyn 以及離線檢索依賴。請準備可執行二進位檔的家目錄、標準 shell、coreutils、tar 和 gzip。生成式模型由內部服務提供。

先停止舊版服務。預設沿用 ~/.codecards-layer1，更新前請備份。若需完全獨立的試用資料夾，請在安裝及後續每次操作前，於該終端機執行以下指令。

```sh
export CODECARDS_HOME="$HOME/.codecards-trial"
```

取得 [main 原始碼 ZIP](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 並解壓縮，在 codecards-main 目錄執行，保留 offline/ 中的安裝腳本、檢查碼和所有分卷。v6.2.0 有 .001 到 .004 四卷，安裝器會核對及合併。若改用完整的 Ubuntu Release ZIP，請核對 SHA-256 後解壓縮至空目錄，在其內執行 sh install.sh 取代第一行。安裝不需 sudo、pip 或外部網路。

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

先停止舊服務並備份工作區。準備 Python 3.9 以上、Git 及 [Mac ZIP](https://github.com/weizhe0422/codecards/releases/download/v6.2.0/CodeCards-6.2.0-Mac.zip)。在下載目錄執行下列命令。

~~~sh
python3 -I CodeCards-6.2.0-Mac.zip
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

匯入會複製完整 `layer1.json` 到團隊資料庫，所有帳號可讀取卡片與已索引原始碼。不要匯入不適合共用的專案。要看次要解析器的結果，請回原工作。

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

### 安全與接手

團隊問答預設關閉。查卡、建立索引、流程圖與手動交接不依賴模型。這項限制只管「團隊工作區」的問答，不會關閉其他工具的補卡、測試連線或檢索功能，也不會授權模型操作其他系統。

**先試一次交接**　在最新版本搜尋「請重啟服務」，填入選用的工單號 INC-42，按「預覽地端 LLM 提問」。操作類問題會在本機攔下，無須設定模型。到「安全與接手」認領，核對來源後填寫處理結果。按「交給人工」也能主動交接，請填入適合分享的摘要。

**啟用唯讀問答**

1. 登入管理員工作台，設定地端模型。以圖書範例匯入團隊工作區，搜尋 E042，於正確的錯誤卡按「設為此工單正解」。
2. 在最新版本開啟「安全與接手」，核對目標模型及端點後選擇「驗證並啟用」。先在本機回放全部標註工單，至少一筆且每筆正解都須進入前五名。未命中時先改進索引或核對標註，人工查卡仍可用。
3. 通過後僅將虛構的 RetryCount 範例送到模型。模型需回傳 JSON 物件，answer 為字串 7，citations 為只含 T1 的陣列。這是格式和引用檢查，無法保證真實工單的答案正確。應另以未參與調整的工單驗收。
4. 回到「工單與卡片」。管理員可預覽問題、最多五張卡片片段、文件標題、版本、端點和模型。確認後才送出。確認限用一次，五分鐘失效。草稿只顯示文字，請對照卡片與行號再判斷。

**何時交還人工**

| 情境 | 系統行為 |
|---|---|
| 問題符合操作或敏感資料規則、查無卡片、候選卡有人工判錯 | 不送模型，建立接手單 |
| 模型逾時、要求交接、引用不符或輸出觸發限制 | 隱藏答覆，建立接手單 |
| 管理員按「暫停問答」 | 立即停止核准新請求，已送出的資料無法撤回。晚到的答覆會丟棄並轉人工 |
| 工作區服務重啟、切換模型設定、建立新快照、修改評卡、正解或文件對應 | 舊驗證失效，重新驗證才能繼續問答 |

**權限與紀錄**　讀者可查卡。審核者、編輯者和管理員可查看本系統的接手單、主動交接及認領。認領人或管理員須填寫結果才能結案。可查看所有未結案與最近 15 筆結案，保留快照編號、版本和證據位置。超出最近 50 個快照時仍列出來源位置。工作區不自動通知值班人員，也不會代替人工填寫外部工單。

只有管理員可放行、暫停及查看問答決策紀錄。紀錄與接手單存入本機 team.sqlite。可按追蹤碼查詢決策、時間、帳號、模型、規則版本及引用。管理員操作以共用身分 Studio 記錄。新紀錄不自動保存問題或回答全文，選填工單號、交接摘要和結案結果會保留。標為正解的查詢仍依工單功能保存。請勿填入敏感資訊。操作關鍵字與憑證檢查可能誤判或漏判，送出前請人工確認。資料庫由本機管理，沒有防竄改保證。

### 建卡品質與共用規則

- 方法、SQL、錯誤以候選行為分母。連結率為至少有一條關聯的卡片占比。人工判正確只計已審卡片。未被候選規則發現的遺漏仍可能存在。
- 查看最近 50 個快照。每版列出前 250 筆異動與前 250 筆缺口，每張卡顯示前 650 字及前 40 條連結。審查結果依內容指紋保留。
- 管理員可把候選呼叫短名核准為 DATA 或 ERROR。啟用、停用會重建所有已登錄分支，請用相同 commit 核對缺口和誤報。跨系統同名函式可能語意不同。
- 17 張歷史工單以修復前匯入快照回放，16 張建出目標方法，Top 1 為 7/17，Top 5 從 7/17 提高到 13/17，HeidiSQL #1557 仍排第一。這批資料參與過調整，不代表新工單或直接登錄 Git 的命中率。

### 本機帳號與權限

| 角色 | 能做什麼 |
|---|---|
| 讀者 | 查詢所有系統、卡片、關聯與文件對應 |
| 審核者 | 另可判定卡片正誤、標註工單正解 |
| 編輯者 | 另可管理文件對應、同步已登錄分支 |
| 管理員 | 使用 Studio 登入碼，另可管理帳號、專案、規則、Webhook 和模型問答 |

管理員在「帳號權限」建立帳號，立即複製只顯示一次的登入金鑰，透過安全管道交付。成員用獨立瀏覽器設定檔開啟 `/hub`，登入有效 8 小時，撤銷帳號會終止其存取權。請勿分享管理員登入碼或已登入的瀏覽器。不同系統間沒有獨立讀取權限。

團隊資料位於工作區 `runs/team.sqlite`，包含完整已索引程式碼、文件網址、工單查詢及審查紀錄。快照會持續累積。停止服務再備份整個工作區，請監控磁碟空間。

### GitLab Push Hook

服務只綁定 127.0.0.1。管理員在「系統與佇列」選擇已登錄分支，產生此系統的金鑰。遠端 GitLab 需要由受控轉送服務只轉送指定的 `POST /api/gitlab/系統編號`，使用本機 Host，保留 `X-Gitlab-Token`、`X-Gitlab-Event`（Push Hook）和 `X-Gitlab-Event-UUID`。相同識別碼不重複排程。工作執行時讀取該分支最新狀態。請勿直接公開整套 Studio。內網部署仍需自行配置 TLS、網路存取控管和反向代理。

## Roslyn

Mac ZIP 內含 Apple Silicon 與 Intel 兩套獨立的 .NET 10 / Roslyn，安裝時只取本機架構。Ubuntu x86-64 也已內建，不必在使用端下載 .NET SDK。Mac 仍需 Python 3.9 以上與 Git。若沿用舊環境設定，請先執行 `unset CODECARDS_ROSLYN`，再執行 `~/.local/bin/codecards doctor` 確認 Roslyn 為 True。

1. 首頁選「混合範例」或「Git 儲存庫」，輸入 Git 路徑與分支。自動偵測會按副檔名處理同一提交內的支援檔案。手動可複選，取消 Delphi 後不必選 Pascal 解析器。
2. C# 使用 Roslyn，PL/SQL 使用共用解析器。Delphi 第一套產生主卡片，其餘用來比對。按「預覽建卡」再確認，完成後查看任務中的語言與檔數。公開預覽只開啟固定範例。
3. 在「卡片關聯」搜尋 E042，沿 PKG_BOOK.RESERVE 查看 TReserveForm.Submit 和 LibraryClient.Reserve。混合範例共 13 張卡、11 條關聯。開啟流程圖時勾選「含候選」。若需團隊共用相同結果，匯入這次快照。
4. 覆蓋率切換 C#，查看非空白行中落在程式卡範圍內的比例。它包含註解和宣告，不能當作正確率。ZIP 含卡片、來源證據、流程圖及覆蓋率，清除暫存不會刪除結果。

只讀取受分析專案的語法樹，不編譯或執行該專案。請參閱 [C# SQL 解析與原文搜尋](#sql)。若有自訂 CODECARDS_ROSLYN，請換成 6.0 的工具或取消覆寫以使用隨附版本。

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

安裝版本放在 ~/.local/share/codecards/releases/6.2.0-摘要，入口為 ~/.local/bin/codecards。安裝程式不修改 PATH、登入腳本或系統服務。重裝會驗證相同版本，保留舊版資料及不同版本的程式。如要切回先前發行版，請先停止服務並使用當時的安裝包和相容的資料備份。解除安裝時可在確認路徑後移除上述命令及不用的版本目錄。請另外管理工作區資料。

完整測試可在解壓後進入 Layer1，執行 `python3 -EsB -X utf8 -m unittest -q`。進階操作請參閱 Layer1/UBUNTU.md、SEMANTIC.md、PILOT.md 及 RETRIEVAL.md。隨附的舊版實驗報告保留各自版本及實測條件。


## 原始碼建置與回放

從原始碼的 `Layer1` 目錄執行 `python3 -B validate_team.py`，以固定的 17 張歷史工單及修復前快照重測匯入後的搜尋。限有可執行 Tree-sitter Pascal 的 Linux x86-64。這是回歸集，不能當成新盲測。

建置者可在準備好 vendor/runtime.tar.gz 後執行 bash tools/add_roslyn.sh 再封裝 Ubuntu。此步驟需 Linux x64、.NET 10 SDK 與建置端網路。執行端不需下載套件。 .NET 和 Roslyn 隨附授權與第三方聲明放在 .runtime/roslyn。原始碼見 https://github.com/dotnet/runtime 與 https://github.com/dotnet/roslyn 。
