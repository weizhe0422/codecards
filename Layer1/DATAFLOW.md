# SQL 來源追蹤｜Data Flow 1.1

1.2 新增條件式追蹤，請見 CONTROLFLOW.md。下列範例沿用 1.1 版的跨 Unit 功能。

## 先查一個案例

假設工程師接到「借閱紀錄查詢後狀態被改掉」的報案。先確認 Git 分支、Commit 與現場部署的對應，再區分讀取與更新的入口。

1. 啟動 app.py，按「跨 Unit 試跑」。這個按鈕以 flow_demo 的三個模擬 PAS 檔建立暫存 Git Repo，使用 flow_config.json 的示範規則。無須連線至真實資料庫。
2. 搜尋 LOAN_INFO，篩選「已連結」。選擇 UPDATE，確認 SaveLoan 如何經過 BuildUpdate、SubmitSQL 和 ForwardToDB，最後把 SQL 交給 CommonService.Execute。相同的元件也收到 LoadLoan 的 SELECT，兩條路徑分開顯示。
3. 點選步驟可看來源檔、行號和程式片段。簡略模式保留原始步驟編號。按「全部」檢視字串、傳參與回傳。點資料表名稱前往資料卡，再按卡片下方的「追蹤 SQL」可回到指定路徑。
4. 清除搜尋，查看「已排除」與「待查」。預覽記錄裡的更新語句沒有寫入關聯。動態表名仍待查。這些結果無法證明線上曾執行、提交或發生特定異常。
5. 下載結果 ZIP，解壓後可單獨開啟 SQL-Flow.html。報告包含程式片段及還原的 SQL，請按原始碼的存取權限保管。清理 Clone 不會刪除此報告。

| 模擬入口 | 追蹤結果 | 對應資料關聯 |
|---|---|---|
| TLoanForm.LoadLoan | BuildQuery 組合 SelectBase 和 QuotedStr(ID)，未知查詢值標為 :CC_VALUE_1 | READS LOAN_INFO |
| TLoanForm.SaveLoan | BuildUpdate 組成 UPDATE，保留 :state 和 :id | UPDATES LOAN_INFO |
| TLoanForm.Preview | SQL 傳給 Logger.WriteLog | 排除 |
| TLoanForm.Unknown | BuildDynamic 使用執行時傳入的表名 | 待查 |

這組範例預期有 10 張程式卡、1 張資料卡、9 條呼叫關聯、2 條資料關聯、4 筆追蹤。名稱、服務及資料表都是模擬資料。

## 套用自己的 Repo

在「Git 分析」輸入 Repo 路徑、分支、系統、站點與環境。要追蹤的 Unit 需在同一份快照，包含 Delphi 原始檔。第一次可先不填 SQL 規則。若已存在同範圍的覆核規則，系統會自動載入。

- 分析器會沿著能辨識的專案內方法繼續傳遞，直到遇到已設定的元件或外部呼叫。請用實際執行 SQL 的元件作為規則終點。把上游組字串的方法設為執行元件會提前中止追蹤。
- 從「共用元件探索」檢查待覆核的呼叫、參數順序及程式碼，核對中介服務契約，選擇適用範圍並試跑。確認後發布並重掃相同範圍。既有手填規則也可使用。詳見 DISCOVERY.md 及 PATTERNS.md。
- 若同一行元件呼叫收到三種來源，可能顯示三次命中。命中次數表示靜態情境數，不能用來估算線上呼叫量。追蹤無須 LLM，程式不會連線 DB 或執行 Repo 中的程式。

## 解讀證據

每筆流程按呼叫情境及參數位置保存。若忽略情境，所有使用同一個共用方法的入口都可能看似會更新資料。查詢影響範圍時，請由 flow_edge 對應到 flow_step，單靠 CALLS 圖做反向展開會混入其他入口。

| 狀態 | 如何判讀 |
|---|---|
| LINKED 已連結 | 規則、SQL 參數位置及操作符合。產生 CANDIDATE 關聯，仍須核對實際路由與 Oracle 物件 |
| PENDING 待覆核 | 已辨識 SQL，尚未確認元件用途。查閱服務實作 |
| UNRESOLVED 待查 | 來源或結構有歧義，或與規則不符。核對 reason 及 gap |
| EXCLUDED 已排除 | 疑似記錄、顯示等用途，或已設定排除。保留可辨識的來源證據 |

cards.json 新增 flows。每筆的 source_card 是直接呼叫元件的方法，steps 內含各來源的 card_id、evidence_id、path、symbol、line、kind、detail。edge_ids 連回 edge。template 為真時，:CC_VALUE_n 是分析器生成的占位符，不代表程式本來使用繫結參數。舊有卡片、sql_calls 及 PL/SQL 關聯仍可照常查詢。短編號只在各自快照內有效。

在 cards.sqlite 反查更新 LOAN_INFO 的程式片段可執行下列查詢。

~~~sql
SELECT f.id, f.service, f.sql_text, t.seq, t.kind, t.method,
       t.path, t.start_line, t.snippet
FROM sql_flow f
JOIN flow_edge fe ON fe.flow_id = f.id
JOIN edge e ON e.id = fe.edge_id
JOIN card d ON d.id = e.dst
JOIN flow_trace t ON t.flow_id = f.id
WHERE d.name = 'LOAN_INFO' AND e.kind = 'UPDATES'
ORDER BY f.id, t.seq;
~~~

## 離線驗證與限制

在 Layer1 目錄執行，輸出目錄需尚未存在。Windows 可將 python3 改為 py -3。

~~~sh
python3 -X utf8 build_cards.py --source flow_demo --config flow_config.json --out loan-run
python3 -X utf8 -m unittest -v
~~~

- 以 Delphi 7 的 PAS 詞法與有限語法分析。支援同類別、Self、uses 匯入的 Unit 函式、明確限定名稱與部分具有宣告型別的接收者。依可見名稱與參數數量比對，省略的預設參數以宣告的預設值補上，無法完整解析型別、同參數數量多載、虛擬派送、別名、全域狀態及物件副作用。
- 追蹤直線流程中的參數、區域指派、Result 或函式名回傳、加號串接、簡單字串清單 Clear、Add、Text 及尾端只有物件 Free 的簡單 try/finally。可將部分比較式中的 QuotedStr、IntToStr 未知純量標記為占位符。動態識別字及任意 SQL 片段不推定資料表。Oracle SQL 只處理既有解析器支援的語法子集。
- 不合併複雜分支、迴圈、例外、條件編譯及 var/out 寫回。部分情況只保留直接可見呼叫或解析缺口。沒有追蹤資料不代表程式沒有讀寫。未涵蓋 C#、跨 Repo、已編譯 DCU、Oracle 端動態 SQL 及欄位沿革。
- 上述規則判定的是已證明的路徑。其餘方法由 delphi_text.py 依原始碼順序讀取，涵蓋 try/except、with、迴圈、case、Format、常數、欄位、巢狀程序、條件編譯與跨方法字串，未知片段保留為 ⟨?⟩。SQL Server 的 `EXEC('…')` 與 `sp_executesql` 另讀取字串內的 SQL。讀得出表名或程序名就建立 CANDIDATE 關聯，並註明「依字串內容還原，需核對實際執行路徑」。
- 尚未登錄任何元件時，未知呼叫收到的 SQL 也列為候選。自製元件的屬性文字，以及分多次交給同一物件的片段也會組合判讀。記錄、訊息、畫面與字串函式除外。登錄元件後，只接受已登錄元件、會轉送 SQL 的本地函式，以及同一類別內設定後有執行的資料集元件。在 A 事件設定、B 方法執行時，關聯掛在設定 SQL 的方法並註明執行位置。看得出是 SQL 卻無法確認資料表時，建立未解析的 QUERY 並列入缺口。每個值最多保留 8 種分支結果，跨方法字串最多重讀 5 輪。
- 文字 DFM 由 dfm.py 讀取元件的 SQL、資料表與程序名稱，作為該元件在方法內的初始值。方法可以整段換掉、用 Add 追加或只改其中一行。元件依本類別的表單、父表單、Frame、變數型別與 WITH 範圍解析，另外沿 DataSet、ProviderName 與 UpdateObject 找到實際送出 SQL 的元件。這類關聯的證據指向 DFM 的行號，literal 在名稱後附上執行元件的檔案與行號。`&TABLE`、`%TableName` 這類巨集視為未知名稱。
- 目前以 12 層呼叫、每方法 128 個分析情境、96 個值傳遞步驟及 128000 字元串接長度限制展開。大型專案可能截斷、漏判或誤判。先抽查已知查詢、更新及只寫 Log 的反例，確認可用範圍。
