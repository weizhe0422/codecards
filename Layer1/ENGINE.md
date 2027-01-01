# Layer 1 試辦版｜Delphi 7 ＋ Oracle PL/SQL

只做程式碼的靜態分析，沿用 CodeCards 的掃描器。無文件解析、模型、外網或 DB 連線。example 是虛構的片段，供分析用，沒有附 DbBridge 實作、Oracle 部署環境與 Package Spec。

跨 Unit SQL 追蹤、SQL-Flow.html 與查詢範例請見 DATAFLOW.md。

## 快速驗證

使用 Python 3.9 以上版本，僅用標準函式庫，解壓後在 Layer1 內執行。Windows 可將 python 換成 py -3。

```sh
python build_cards.py --out trial01
python lookup.py trial01/cards.sqlite E042
python -m unittest -v
```

每次輸出至新目錄。sample/cards.json 與 sample/cards.sqlite 已預先產生。schema.sql 是實際使用的 SQLite DDL，lookup.sql 的 :message 綁定程式中的字串。結果由 E01 回到 C03，再回到 C02、C01。C02 與 C03 僅以自製元件內的固定字串相連，故向上追溯至 Delphi 時仍標 CANDIDATE。反查最深 30 條邊，會跳過環路。

## 試跑自己的系統

1. 每次只選一套系統、一個站點、一個環境、單一版本及單一 Oracle 解析範圍。準備本機原始碼及對應的 PL/SQL 匯出文字。同名程序的不同站點版本分開建置。不要放入帳密。
2. 複製 pilot.json 為 local.json，調整 system、fab、environment、revision、wrappers。只將第一個參數為程序名稱的自製函式放入 wrappers，例如 Db.Call。target_map 為對應原始名稱至匯出檔中名稱的可選設定，結果仍為候選。清掉不適用的 terms。db_service、deployment_ref 可另填，僅作標記，程式不會驗證部署狀態。
3. Delphi 7 的二進位 DFM 先轉為文字。讀檔優先使用 UTF-8 或有 BOM 的 UTF-16，備援為 CP950。以同一份快照保留 .pas、.dfm、.pkb、.sql 等原始檔名與行號。
4. 執行下列命令。先讀 gap，再查看 edge 及 evidence。索引與輸出都含原始碼，必須沿用原始碼的權限範圍。

```sh
python build_cards.py --source ./src --config local.json --out trial02
python lookup.py trial02/cards.sqlite E042
```

## 檢查資料

每份 cards.sqlite 只包含一個 scope。跨庫匯入時，所有主鍵及外鍵都要加 snapshot，不能直接按 C01 等短編號合併。snapshot 由來源指紋、設定與範圍產生，與實際部署證明分開。保存引擎版本以便正式版重建。logical_key 只供快照內辨識，跨版本的改名、多載、搬檔及錯誤位置改動需要另行比對。

| 儲存位置 | 用途與粒度 |
|---|---|
| card、code_card | 一個有實作的 Delphi 類別方法或 PL/SQL 程序、函式一張。signature_raw 只擷取可辨認的單行宣告。 |
| data_card | 沒有資料字典時，依 SQL 檔案及原始名稱合併為暫存引用。owner、object_type 未查證時為空。名稱不代表實體物件已解析。 |
| error_card | 一個可辨認的拋錯位置一張。相同程序及錯誤內容以 site_no 區分。guard_raw 只保存直接 IF 條件。 |
| evidence | 檔案、SHA-256、行號、片段。卡片記定義或初次引用，關聯各自有證據。 |
| binding | DFM 事件綁定到方法。同一個方法可有多個入口。 |
| edge | 每處分析到的呼叫、資料存取、拋錯各一筆。STATIC 表示程式中的文字或結構證據，CANDIDATE 表示尚未核對的連結。 |
| gap | 未能解析的名稱、動態呼叫或語法。沒有記錄不等於完整解析。 |

SQLite 範例查詢如下。

```sql
SELECT * FROM trace WHERE target='BOOK_INVENTORY';
SELECT * FROM trace WHERE caller='PKG_BOOK.RESERVE';
SELECT * FROM gap;
SELECT * FROM binding;
SELECT * FROM data_card WHERE resolution='UNRESOLVED';
```

## 適用範圍

這是有限語法的詞法掃描示範，非編譯器。涵蓋文字 DFM 的事件與元件內 SQL、同類別呼叫、已設定的固定程序字串、PL/SQL 套件、型別本體、觸發器與檢視表、直接 SQL 及簡單 IF 內的固定 RAISE_APPLICATION_ERROR。Delphi 例外區塊、條件編譯、巢狀控制流程與動態 SQL 只建立候選。未涵蓋 .NET、同參數數量的多載、完整的跨類別與繼承解析、資料表欄位沿革、同義詞和遠端實體解析。因而可能漏抓或誤判。未標記的動態目標或無法唯一對上的目標應保留原始來源，待擴充解析器後重建。SQL 出現在程序中無法證明它已執行、提交或造成某次事故。

正式環境可先將執行環境的資料字典匯出成受控快照。核對物件與同義詞，再以 DB、Owner、Object Type、Object Name 建立資料卡，將欄位及條件放在個別 SQL 存取邊。對於實際部署版與自製元件，另用部署紀錄、連線對照及 TEST 呼叫紀錄驗證。
