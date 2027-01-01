# 依條件追蹤 Delphi SQL｜Control Flow 1.2

## 從 B 站報案開始

模擬情境是「只有 B 站看不到更新後的借閱狀態」。先核對 B 站的部署版本、使用者實際輸入與資料庫服務。Git 分析頁的站點欄位用於區分分析範圍，無法作為執行時的 Site 值。

1. 在 Layer1 目錄執行 Start-Windows.bat 或 python3 -X utf8 app.py，按「站點分支試跑」。工具會從 branch_demo 建立暫存 Repo，經過與一般工作相同的 Git 分析流程。
2. 在「SQL 來源追蹤」的「路徑條件」下拉選單選 Site = 'B'，再按「已連結」。應看到查詢與更新各一筆，都經過 CommonService.Execute。
3. 選擇 SELECT，展開 SiteQueries.BuildQuery 的條件證據。程式先判斷 A，再判斷 B。核對查詢表 LOAN_B、欄位及 LOAN_ID 條件。點 LOAN_B 進入資料卡。
4. 在資料卡選取 UPDATES 的條件連結，回到 SaveLoan 的 CASE 路徑。比對更新表和篩選條件，切換 Site = 'A' 對照。兩站走不同資料表可作為排查線索，仍需執行紀錄來確認資料是否更新、提交與實際讀取。
5. 清除條件後查看「待查」與「已排除」。未知站點的查詢使用動態表名。更新則提前 Exit，沒有後續的 SQL 呼叫。預覽只寫 Log。
6. 下載 ZIP，解壓後開啟 SQL-Flow.html 可離線查詢結果。跨卡片跳轉在平台內提供。報告含 SQL 和程式片段，保管方式請比照原始碼。

| 入口 | 同一路徑必須符合的條件 | 結果 |
|---|---|---|
| LoadLoan | Site = 'A' | READS LOAN_A |
| LoadLoan | NOT (Site = 'A') 且 Site = 'B' | READS LOAN_B |
| LoadLoan | NOT (Site = 'A') 且 NOT (Site = 'B') | 表名待查 |
| SaveLoan | Site = 'A' | UPDATES LOAN_A |
| SaveLoan | Site = 'B' | UPDATES LOAN_B |
| Preview | Site = 'A' | Logger.WriteLog，排除 |

所有站點、資料表與中介名稱皆為範例。此快照有 8 張程式卡、2 張資料卡、6 條方法呼叫關聯、4 條資料關聯。6 筆 SQL 追蹤中有 4 筆已連結。每條追蹤對應一個靜態路徑情境，並非線上執行次數。

## 自有系統

選擇已授權的 Repo 和分支，指定正確系統、站點與環境。先確認 SQL 中介服務名稱及參數位置，或依 DISCOVERY.md 試跑與覆核。分支分析預設啟用，無需額外模型。尚未驗證的元件只能形成待覆核候選。資料連結維持 CANDIDATE。若從 1.1 升級，舊 ZIP 可繼續查看，需重掃才能新增條件證據。

條件選單逐一比對每個完整述詞。選 Site = 'A' 不會匹配 NOT (Site = 'A')，但會包含另有附加條件的路徑。若原始碼只有 IF A ELSE，另一條路徑顯示 NOT (A)，不會自行推定為 B。選單不會模擬執行或推導所有等價條件。相同變數名可能出自不同方法，請核對檔案與行號。

## 分析行為與保護範圍

- controlflow.py 解析 IF、ELSE IF、ELSE、巢狀 BEGIN / END、CASE OF、逗號分組、預設分支與無參數 Exit。支援布林變數、NOT、單一識別字與字串、非負整數或布林常值的等於與不等於。
- 已知常值會剔除不符合的分支。未知輸入會分開探索，保留各自的區域變數與回傳值。直接傳參和簡單別名保留相同值的條件限制，重新指派後以新值繼續。遇到 Exit 只結束當前方法，保留此前的 Result。
- 追蹤保留呼叫前已走過的條件，包括不影響 SQL 內容的分支。共用前段的元件呼叫只記一次。分支匯合後，同一行可能依情境出現多次。之前走過某個條件不表示它就是異常原因。
- 未支援任意布林算式、大小比較、含參數的函式條件、CASE 範圍、迴圈、一般例外、前置處理、完整物件狀態與副作用分析。遇到未支援的區塊會留下待查或解析缺口，亦可能漏判。這些區塊中的 SQL 另由 delphi_text.py 依字串內容還原成候選，見 DATAFLOW.md。此版著重 Delphi 傳送 SQL 的路徑，未擴充 Oracle PL/SQL 內部或 C# 的控制流程。
- 每個入口最多 64 條路徑，每條最多 48 次分支判斷，語法巢狀上限 24 層，每個 CASE 最多 64 組及 256 個標籤。超限請查看解析缺口。已有的呼叫深度與方法情境上限見 DATAFLOW.md。大量獨立判斷會迅速增加路徑數，不宜將結果當作完整覆蓋率。

## 介接與驗證

cards.json 的 flows[].conditions 是依序排列的條件。steps 中 kind 為 branch 的列保留該條件的來源方法、檔案、行號及證據。test_line 對應 IF 或 CASE，line 對應判斷或 CASE 標籤。basis 的 literal 表示有常值可比對，path 表示依路徑列出。條件證據在介面與匯出中集中列於資料流步驟之前。

SQLite 的 branch_trace 檢視表可反查影響同一資料表的不同路徑。以下以 LOAN_B 為例，保留每條路徑的全部條件。

~~~sql
SELECT b.flow_id, e.kind, d.name, b.origin, b.path,
       b.test_line, b.arm_line, b.predicate, b.basis
FROM branch_trace AS b
JOIN flow_edge AS fe ON fe.flow_id = b.flow_id
JOIN edge AS e ON e.id = fe.edge_id
JOIN card AS d ON d.id = e.dst
WHERE d.name = 'LOAN_B'
ORDER BY b.flow_id, b.seq;
~~~

在 Layer1 目錄執行以下指令可建立獨立測試結果。輸出目錄需尚未存在。Windows 可將 python3 改為 py -3。

~~~sh
python3 -X utf8 build_cards.py --source branch_demo --config branch_config.json --out site-run
python3 -X utf8 -m unittest -v
~~~
