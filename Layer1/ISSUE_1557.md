# CodeCards Studio 2.1｜HeidiSQL #1557 永久回歸

## 實測入口

在 Layer1 使用 sh Start-Ubuntu.sh 後從 Git 分析頁點「#1557 回歸實測」。這裡讀取本次全專案實測快照，無需網路、帳號或 LLM。上方兩個按鈕切換 HeidiSQL 修復前後，統計的箭頭則比較 CodeCards 2.0 與 2.1。工作台的卡片與候選連線都直接來自 2.1 正式建卡流程。

1. 在卡片索引輸入 Empty Table(s) 或 spEmptyTable，選事件方法。Caption 與事件在同一個 DFM 物件時會一起索引。另支援以 SQL 前綴搜尋命中的路徑。搜尋範圍不含任意方法全文。
2. 在 SQL 來源追蹤切換 ngSQLite 與 ngMySQL。本案依報案指定 ngSQLite，其他專案預設顯示第一條候選分支。卡片可點選。選擇資料卡或錯誤卡後，僅列出與它有關的路徑。回到畫面操作可切換全部分支。
3. 展開「核對原始碼與例外條件」。查 main.pas 第 4485 行、dbconnection.pas 第 3052 行及第 1539–1540 行。查看第 3713 行與第 3744 行的不同例外條件。第 3713 行屬於 SQLite 準備 SQL 失敗的候選拋錯位置，並未動態偵錯 Windows 客戶端。
4. 修復前後 SQLite 測試分別保留 3 筆及 0 筆。表結構與對照表不變。兩版程式卡總數相同，應比對分支前綴和執行結果。

## 每次發行重跑

在完整解壓的 Layer1 目錄執行。需 Python 3.9 以上、Git、內附 Linux x86-64 解析器與相容的 glibc。程式不需要外部連線。測試失敗會回傳非零狀態。

```sh
sh Start-Ubuntu.sh --issue-1557
sh Start-Ubuntu.sh --self-test
python3 -Es -X utf8 -m unittest -q
```

以上三個入口均包含 test_issue1557.py。專項測試從有校驗值的 issue1557/sources.zip 取出兩個提交的 main.pas、main.dfm、dbconnection.pas 及 const.inc，分別交由正式 compile_cards 與三套 Parser 重建，不依賴外部 Repo。相同的三個未修改檔只存一次。內附真實來源切片用於定期回歸，並未把它當作完整專案。另有不依賴本專案名稱的合成案例檢查不同識別字、重複建構函式、字串及註解，並檢查選錯分支能否被攔下。

- 自動檢查 DFM 文字、事件、4 個關鍵方法、單參數多載、設定鍵、跨 Unit 候選呼叫、5 個分支、動態資料引用與例外條件。建構函式與 SQL 分支必須對應。修復後仍保留 MySQL、Interbase 的 TRUNCATE。
- 每套各測兩版、每版三種表名寫法。僅接受 TRUNCATE 或 DELETE FROM 兩種前綴以及固定測試表名，使用獨立 SQLite 記憶體資料庫。沒有外部 SQL 服務。舊版應失敗，新版應成功。
- 對每次完整 Git 掃描，也可以直接呼叫 test_issue1557.check_issue(doc, i)，其中 doc 是該套的 layer1.json，i 為 0 或 1。完整實測檔內含根目錄 Tree-sitter Pascal 及 parsers/builtin、parsers/ast 的結果。

## 本次完整 Git 實測

來源 https://github.com/HeidiSQL/HeidiSQL/issues/1557  
父提交 2101c73b4acbcf2b810ca7b3166d790cee5b6010  
修復 https://github.com/HeidiSQL/HeidiSQL/commit/8bab9bfa76ad4d6e1ac9ee6b38a375df598d4e52

兩份原始 GitHub 封存檔重建的 Git 快照，tree 與 commit ID 已對照上游，730 個檔案、212 個 .pas。分支 before、after。原報案人為 Windows 10 / HeidiSQL 11.3.0.6295 / SQLite 3，父提交並未證實等於其安裝版本。此版上游採 Delphi 10.4，無法直接代表本地 Delphi 7、Oracle 或中介服務。上游檔案遵循所附 issue1557/LICENSE。另見 https://github.com/HeidiSQL/HeidiSQL/blob/2101c73b4acbcf2b810ca7b3166d790cee5b6010/readme.md 。

比較採共用前處理開啟、WIN32 和 VER340、只建立卡片，使用同一 Repo、兩個提交，分別交給 2.0 和 2.1。舊版原有修復前控制組沿用同設定的上次實測，另跑修復後控制組。2.1 兩個提交均重跑。未使用額外 LLM 或後製腳本補入關聯。結果摘要見 issue1557/results.json，兩份主卡片快照在 measured.zip。issue_report.py 負責封裝及驗收，未參與卡片推導。

| 解析器 | 程式卡 2.0 → 2.1 | 關聯 2.0 → 2.1 | 本案 4 方法 | 本案候選分支 |
|---|---:|---:|---:|---:|
| Tree-sitter Pascal | 1101 → 2089 | 331 → 980 | 0 → 4 | 0 → 5 |
| CodeCards | 1036 → 1985 | 331 → 980 | 0 → 4 | 0 → 5 |
| DelphiAST | 1107 → 2097 | 331 → 980 | 0 → 4 | 0 → 5 |

各套分別產生 5 張動態資料引用及 15 張 Delphi 錯誤卡。資料引用為五個資料庫分支對同一個執行期運算式的操作。全專案 Pascal 可判讀檔數從 61 增至 71，仍有 141 個檔案無法判定有效行覆蓋率。前次關閉前處理的診斷模式本來就找得到 4 個方法，但未連起 SQL。兩種模式不可混用比較。建卡數與有效行計數不衡量正確率。Parser 共享這一層 SQL 與 DFM 分析。

## 適用邊界與交換格式

- 共同前處理可處理相對路徑、巢狀條件、純常數區塊，保留主 Unit 原始行號。遇到未支援內容、循環、含方法或執行敘述的 INC 仍會明確略過。未驗證所有 Delphi 編譯器語法或設定。
- 內建 delphi.indexed-prefix.v1 由共用分析器執行。適用同一接收者的 Query、Execute 或 ExecSQL 單行呼叫，搭配單參數 getter、以鍵值讀取的索引陣列、case 分支的 DELETE FROM 或 TRUNCATE 字串、型別建構函式及直接繼承方法。這是內建的結構規則，並未經 LLM 產生或發佈成可任意編輯的 Pattern。多行組字、任意遠端路由、其他 SQL 形式與不明確型別仍需核對。
- 文字 DFM 的 Caption 可以索引，包括字碼、引號與字碼混寫及跨行的標題。資源字串、翻譯或動態改標題可能遺漏。動態例外辨識 raise 類別.Create(訊息來源) 的單行形式。近行條件只作靜態參考，未做完整路徑可達性證明。
- Layer 1 規格 1.1.0 與引擎 cards-2.1。新欄位 ui_label、sql_route、LOOKUP、TRUNCATES、DELPHI_RAISE、DYNAMIC。動態錯誤的 error_number、message_literal 為 null，卡片 name 顯示類別及訊息來源。資料表引用維持 UNRESOLVED，切勿拿 placeholder 當實體表名。SQLite 及 JSON 都保存這些資料，工作台與驗證器相容舊 1.0.0。舊快照不會自動重建，需重新掃描。此前的 CARD_SPEC.md 為舊版基線，外部消費端應以匯出時的 layer1.schema.json 為準。
