# CodeCards 6.1　程式碼建卡規格

先升級團隊工作區，再匯入 Studio 建卡結果。一般輸出沿用 1.1.0。含 `trigger`、`view`、`component` 的結果使用 1.2.0，v6.0 讀取器無法直接匯入。舊工具若僅需卡片，可在 6.1 原始碼根目錄執行 `python3 -IB Layer1/card_contract.py layer1.json --export-v60 compat.zip`。請先從結果 ZIP 解出 layer1.json。相容檔將前兩種標為 procedure、元件標為 method，在 gap 和 original-kinds.json 記錄原種類，保留卡片 ID 與關聯。相容檔不含完整原始碼索引，也不能取代 Studio 工作檔。請保留原始結果。

## 歷史格式

適用於 Layer 1 格式 1.0.0。主交付檔為 layer1.json，對應 layer1.schema.json。兩者均由產生器輸出。Cards.html 內嵌同一份資料，可以離線閱讀或還原 JSON。範例為虛構程式碼。

## 如何驗收一張卡

在平台的「Git 分析」保留「只建立卡片」，按「圖書範例」。下載「離線卡片 HTML」或 ZIP 中的 Cards.html。查看 PKG_BOOK.RESERVE，然後逐一點擊關聯卡片並展開證據。

| 要驗證的項目 | 預期結果 |
|---|---|
| 入口與實作 | Reserve.dfm 第 5 行的 OnClick 綁定 Reserve.pas 第 17 行的 btnReserveClick。事件不另建第四種卡。 |
| 直接呼叫 | btnReserveClick 在第 19 行呼叫 Submit。Submit 在第 24 行使用 Db.Call，固定字串指向 PKG_BOOK.RESERVE，該連結標為候選。 |
| 同一引用有兩種操作 | PKG_BOOK.pkb 第 6 行讀取 BOOK_INVENTORY，第 12 行更新同一張引用卡。兩條關聯各有行號。 |
| 同名資料物件 | BridgeDemo.pas 透過 DemoGateway 查詢及更新 BOOK_INVENTORY。這兩筆共用另一張引用卡。未確認資料庫對照前保留兩張。 |
| 錯誤觸發位置 | 搜尋 E042，核對第 8–9 行的 p_qty > v_available、-20042 及拋錯方法。 |
| 解析缺口 | 在「解析缺口」核對 BridgeDemo.pas 的動態表名。無法確定目標時不建立虛構資料卡。 |

平台範例含 BridgeDemo.pas，預期 6 張程式卡、3 張資料卡、1 張錯誤卡、8 筆關聯、1 筆事件綁定。命令列預設 example 缺少此額外元件，預期 3、2、1 張卡及 6 筆關聯。

## 資料契約與切分粒度

每次建卡只接受一個來源快照。最外層 schema_version 與 engine 分別記錄交換格式和引擎版本。scope 保存 system、fab、environment、revision、db_service、deployment_ref、snapshot。Git 模式記錄完整 commit，資料夾模式的 revision 由使用者填寫。未指定站點與環境時應在建立正式資料庫前補齊。每個來源系統請使用唯一、固定的名稱，特別留意不同群組同名的 Repo。

每張卡具有 id、uid、match_key、type、name、evidence_id、fields。下表中的 fields 是必有欄位，無法辨識或未確認的可空欄位用 null 表示。精確型別和空值規則見 JSON Schema。

| type | 建立與合併規則 | fields |
|---|---|---|
| CODE | 每個已辨識且有實作的 Delphi 方法，或 PL/SQL 程序、函式、觸發器、檢視表各一張。表單檔裡存有 SQL 而看不到開啟它的方法時，該元件以 kind=component 另建一張。同名實作分開，宣告和事件不重複建卡。 | language、kind、qualified_name、signature_raw |
| DATA | 每個來源檔案、服務範圍及原始 SQL 名稱組合各一張。直接引用用來源路徑，中介服務用服務名稱與來源路徑。每次辨識的操作都保留關聯。 | raw_name、owner、object_type、resolution、reference_scope |
| ERROR | 每個支援的拋錯位置一張。同一程序內相同代碼與訊息依出現次序編號，保留各自的條件。 | mechanism、error_number、message_literal、guard_raw、site_no |

signature_raw 只保留能辨認的單行宣告。資料卡的 resolution 為 UNRESOLVED，SQL 中的引用即使是靜態文字也不能證明實際 owner、表、檢視表或同義詞。PL/SQL 錯誤卡支援簡單 IF 後直接呼叫 RAISE_APPLICATION_ERROR，且代碼與訊息皆為常值。Delphi 錯誤卡取自 raise 例外類別的 Create 或 CreateFmt 訊息，執行期內容以 ⟨?⟩ 表示。未知條件、巢狀例外或 ShowMessage 之類的畫面訊息可能漏掉。未完整支援 C#、二進位 DFM、跨資料庫動態路由或任意動態 SQL。

## 識別與儲存

| 欄位 | 何時使用 |
|---|---|
| id | 例如 C01、D01、E01。只用在本次快照內連結。不同 ZIP 的短編號可重複。 |
| uid | 匯入多份結果時辨識一張快照卡。由 snapshot 與 match_key 計算。相同程式、設定及相同版本重跑可重現。 |
| match_key | 用於尋找可能對應的卡片。刻意排除 revision 和行號，換版或插入無關方法後有機會保持不變。不可當作跨版本主鍵。 |
| snapshot | 依檔案清單及內容指紋、設定與來源範圍計算。未納入實際 Oracle 部署狀態。 |

match_key 使用格式版本、系統、站點、環境、資料庫別名、卡片種類和下列資訊。精確序列化與摘要計算見 card_contract.py 的 match_key 及 digest。

- CODE 使用語言、路徑、限定名稱、原始宣告、同宣告序號。
- DATA 使用引用範圍與引用名稱。
- ERROR 使用所在程式卡的 match_key、代碼、訊息及同訊息出現序號。

搬檔、改名或宣告排版變更可能改變比對鍵。同樣訊息的多個位置或多載重排，可能交換對應關係。兩個系統若誤填相同範圍，match_key 也可能相同。避免直接跨快照合併。匯入時保留 snapshot 加上原始 id 的對照，關聯、事件、SQL 證據也要按快照隔離。

## 關聯與證據

| edge.kind | src → dst | 證據 |
|---|---|---|
| CALLS | CODE → CODE | 可辨認的程式碼呼叫 |
| DB_CALL | CODE → CODE | 資料庫呼叫元件、程序字串及唯一目標 |
| READS、INSERTS、UPDATES、DELETES | CODE → DATA | 每個使用位置分開，讀寫不互相覆蓋 |
| RAISES | CODE → ERROR | 每張錯誤卡對應一個來源 |

- edge 另含 id、resolution、evidence_id 與 literal。STATIC 有文字或結構依據，CANDIDATE 需核對映射或元件規則。兩者均不保證執行時必定經過。SQL 寫在表單檔時，evidence_id 指向 DFM 的行，literal 在名稱後附上執行元件的檔案與行號。
- evidence 含 id、path、檔案 sha256、start_line、end_line 和 snippet。行號從 1 起算，包含最後一行。資料卡記首次引用，各操作以 edge 的證據為準。
- binding 紀錄 DFM event、目標程式卡 target、evidence_id。sql_calls 依 edge_id 補充 rule_id、service、method、sql_arg、call_line、operation 與 sql_text。sql_arg 從 1 起算。
- gap 記錄檔案、起始行與原因，不計入卡片數。找不到唯一目標不應猜測。缺口清單不保證涵蓋所有未識別語法。

## 獨立驗證

在解壓後的 Layer1 目錄執行，trial15 必須是不存在的新目錄。只需 Python 3.9 以上與標準函式庫。

```sh
python build_cards.py --cards-only --out trial15
python card_contract.py trial15/layer1.json
python -m unittest -q
```

JSON Schema 驗證欄位、型別、列舉值及必要欄位。離線檢查器另檢查識別碼、端點類型、證據引用、事件目標、拋錯來源及 SQL 規則連結。PASS 只表示輸出符合這些約束。沒有重新讀取來源檔、驗證片段真偽、執行程式或測量解析召回率。要量測漏抓率，需額外建立獨立人工標註樣本。

SQLite 保留既有 card、code_card、data_card、error_card、edge 等表，新增 card_identity、card_contract 及 card_record 檢視表。可用以下查詢核對資料引用與操作證據。

```sql
SELECT c.uid, c.name, d.reference_scope, e.kind, e.resolution,
       v.path, v.start_line, v.snippet
FROM card_record c
JOIN data_card d ON d.id=c.id
JOIN edge e ON e.dst=c.id
JOIN evidence v ON v.id=e.evidence_id
WHERE c.name='BOOK_INVENTORY'
ORDER BY d.reference_scope, v.start_line;
```

輸出包含原始碼，清除 Clone 後仍可閱讀。請依內部原始碼權限儲存 HTML、JSON、SQLite 及 ZIP。
