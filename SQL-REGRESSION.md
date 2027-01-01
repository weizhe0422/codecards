# CodeCards 6.1 SQL 回歸測試

6.1 在原有的 57 案外，新增 [6 個 Delphi 與 PL/SQL 反例](Layer1/test_sql61.py)。另有 765 組固定輸入與隨機程式，分母和比較方法分開計算。參閱 [SQL 路徑驗證](SQL61-VALIDATION.md)。

[三語言測試資料](Layer1/sql57.json) · [離線驗證](Layer1/test_v6.py)

下列 19 組讀寫目標各有 C#、Delphi 與 PL/SQL 三個版本，共 57 案。C# 使用原始輸入。Delphi 用相同查詢搭配字串組合及已設定的 Bridge.Query 或 Bridge.ExecSQL。PL/SQL 涵蓋 OPEN FOR、EXECUTE IMMEDIATE 與 DBMS_SQL.PARSE。各語言的寫法依可用語法調整。驗證項目包含讀寫集合完全相符、產生 QUERY 卡、表名能找到 DATA 卡。多出 CTE 別名或漏掉一張表皆視為失敗。下表的解析狀態僅對應原來的 C# 案例。

[原始 C# 案例與預期讀寫表](Layer1/sql19.json) · [測試](Layer1/test_sql51.py) · [官網範例](https://weizhe0422.github.io/codecards/#sql)

19 種已知寫法使用固定的合成表名。每一案核對 Studio 和團隊 Git 索引的完整讀寫集合、資料卡、表名搜尋與覆蓋率狀態。第 4 案的表名可還原，條件值要等到執行時才可確定。19 案都應找到預期的資料卡，完整解析 18 案、候選 1 案。這是特定案例的回歸測試，不能推估內部系統的正確率。

| 編號 | 寫法 | 讀取 | 寫入 | 狀態 |
|---|---|---|---|---|
| 1 | 多層JOIN與EXISTS | PROD.ZX_LOT_EVT, REF_D, SYS_A, SYS_B | — | 已解析 |
| 2 | 先存區域變數 | PROD.ZX_LOT_EVT, REF_D, SYS_A, SYS_B | — | 已解析 |
| 3 | 跨行加號串接 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 4 | 插值參數 | PROD.ZX_LOT_EVT, SYS_A | — | 候選 |
| 5 | StringBuilder分段 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 6 | WITH及別名 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 7 | DAL.GetData | PROD.ZX_LOT_EVT | — | 已解析 |
| 8 | Oracle逗號連接 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 9 | DB-Link | PROD.ZX_LOT_EVT@REMOTE, SYS_A | — | 已解析 |
| 10 | 引號識別字 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 11 | 拆分表名 | PROD.ZX_LOT_EVT | — | 已解析 |
| 12 | 常數欄位 | PROD.ZX_LOT_EVT | — | 已解析 |
| 13 | Dapper泛型查詢 | PROD.ZX_LOT_EVT | — | 已解析 |
| 14 | 變數及逗號連接 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 15 | 變數及JOIN換行 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 16 | 變數及同一行JOIN | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 17 | 直接多行常值 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 18 | 類別欄位與另一方法 | PROD.ZX_LOT_EVT, SYS_A | — | 已解析 |
| 19 | MERGE來源及目標 | PROD.ZX_LOT_EVT | SYS_A | 已解析 |

## 重跑

進入安裝後的版本目錄或原始碼 Layer1 目錄。使用原始碼時，以 CODECARDS_ROSLYN 指定 6.0 執行檔的絕對路徑。測試只分析範例，不連線 Oracle，也不執行受分析的 C#。

~~~sh
python3 -EsB -c 'import polyglot; assert polyglot.ready()'
python3 -EsB -m unittest -v test_sql51 test_v6
~~~

額外檢查跨方法條件回傳值、Delphi 元件配對與未執行的 SQL、跨檔呼叫、動態名稱、巢狀 CTE、SQL 註解與引號、分頁、快照隔離、快取失效、混合語言匯入、未建卡原文命中和 HTML 轉義。瀏覽器驗收在 tools/test_sql_browser.py。日後加入未見過的內部案例時，請先移除帳密、主機及業務資訊並保留原來的串接方式。
