# 工單案例庫｜2.2

在 Layer1 目錄執行 `sh Start-Ubuntu.sh`，按首頁「工單案例庫」。主頁呈現已儲存的回測，切換選單不會重新解析。要看 #1557 的 SQLite 行為測試，可回首頁另開「#1557 回歸實測」。

## 一張工單怎麼讀

以 #1516 為例，報案人說匯出單一大表時無法取消。看「搜尋候選」第一名的取消按鈕，再對照「修復前原始碼」及「提交差異」中的 DoExport。按鈕雖與問題相關，卻不是維護者修改的地方。這一題採第 1896 行作為代表行，其他兩個改動點也在同一方法。

- 原始工單標題直接取 GitHub 英文標題。中文名稱只用於顯示。另一組將人工從報案內容整理的英文線索附加至原標題，並非自動生成。名次變差也保留。
- 搜尋前，先依修復前版本建程式卡。只把報案字串與卡片交給評分器。按名稱、Caption、綁定事件、SQL 分支、原始碼詞彙比對，稀有詞加權並抑制重複詞。英文拆分大小寫及部分字尾，中文採相鄰雙字，不自動翻譯。排序工具只供本案例庫使用。
- 排好後才用相對路徑、完整方法與修復前行號對答案。內建資料另核對該行文字與提交中被移除的文字。以方法為評分單位。查詢前五名只問能否帶到正確方法，搜尋畫面底色顯示詞彙命中的行，不代表定位到精確故障行。無匹配時不以零分候選補滿。未建卡也列入分母。
- 這是已知修復的歷史回測。案例都是單一上游且限有明確變更位置的工單，不構成生產命中率。未執行 Windows 客戶端、MariaDB、SQL Server 或 PostgreSQL，五個新增案例只比對原始碼。#1557 的獨立測試另有 SQLite 記憶體驗證。

## 用自己的工單

1. 在 Git 分析掃描實際受影響的修復前分支，核對提交。請保留結果。只有主解析器會用於該工作的團隊回測。
2. 進入「工單案例庫 → 測試團隊工單」。填工單編號、報案人原話、修復前的檔案相對路徑及行號。使用已結案的工單。可選填補充詞及完整限定方法。若修復只新增程式，請先由工程師指定原來就存在的相關行。補充詞不要寫進已知修復符號。
3. 按執行回測。可連續測不同工單。本機服務由結果 ZIP 開啟快照，頁面上的工單只暫存，不會自動寫入共用案例庫。存檔前請先移除帳密與個資。
4. 每個快照按一次「下載本次卡片快照」，再「匯出重跑清單」。保留瀏覽器下載的原檔名，將 suite.json 和各份以快照指紋命名的 JSON 放在同一個受控目錄。匯出結果含原始碼，請依內部存取權限管理。若只要查看當次評分可匯出本頁結果。重新整理或清除暫存後不保留清單。

```sh
sh Start-Ubuntu.sh --issue-bench --suite /path/to/private/suite.json --out /path/to/private/run1
```

團隊清單以 UTF-8 JSON 陣列保存。每筆含 id、title、keywords、revision、path、line、method、snapshot、layer1、max_rank。預設以標題排名 5 名內為門檻，任一筆未達標回傳非零狀態。補充詞名次僅供比較。範本保留指紋，拒絕錯版本、錯快照及案例目錄外的路徑。重跑使用保存的卡片，不會重新 clone。換引擎後請先重建卡片並以新快照重新匯出清單。團隊測試依工程師指定的位置核對，沒有自動驗證內部修復提交。

## 離線重新建卡

從解壓後的 Layer1 目錄執行。需要 Python 3.9 以上、Git、相容的 Linux x86-64 環境及隨附的原生解析器。不需要 LLM 或 GitHub 連線。使用新的輸出目錄以保留上次結果。

```sh
sh Start-Ubuntu.sh --issue-bench --out /tmp/bench-all
sh Start-Ubuntu.sh --issue-bench --engine tree --out /tmp/bench-tree
sh Start-Ubuntu.sh --self-test
```

第一行執行六張工單與三套 Parser 共 18 組建卡，第二行只跑 Tree-sitter，亦可指定 builtin 或 ast。二者產生 report.html、results.json。自我檢查只跑案例庫完整性、評分器及既有平台驗證，沒有包含全部 18 組重建。完整回歸會比對 benchmark/baseline.json，原已涵蓋的行遺失，或任一組從第 1、2–5、6–20、21 以後、未命中降至較差級距，即回傳非零狀態。通過僅代表沒有跌出既有級距，不等於全部命中。

## 資料來源與範圍

上游 https://github.com/HeidiSQL/HeidiSQL 及 issue1557/LICENSE。benchmark/cases.json 保存工單標題、補充詞、修復 SHA、父提交 SHA、目標方法與提交差異。benchmark/fixtures.zip 取自各父提交的 GitHub 封存檔，核對封存檔版本標記。收錄 source 直屬 .pas、.dfm、.inc，依 SHA-256 去重，檔名對應見 manifest.json。未包含子目錄、第三方元件或完整 Git 歷史，因此卡片數不宜與 2.1 全專案報告比較。使用共同前處理、WIN32、VER340、UTF-8 及 CP1252 備援。原始建置條件不保證與所有報案人相同。

| 工單 | 報案 | 修復前參考位置 |
|---|---|---|
| [1557](https://github.com/HeidiSQL/HeidiSQL/issues/1557) | 清空資料表 | dbconnection.pas L3052 |
| [1537](https://github.com/HeidiSQL/HeidiSQL/issues/1537) | 只有註解的篩選 | main.pas L5892 |
| [1516](https://github.com/HeidiSQL/HeidiSQL/issues/1516) | 匯出取消 | tabletools.pas L1896 |
| [1583](https://github.com/HeidiSQL/HeidiSQL/issues/1583) | SQL 日誌分隔符 | apphelpers.pas L3033 |
| [1673](https://github.com/HeidiSQL/HeidiSQL/issues/1673) | 欄位文字截斷 | dbconnection.pas L9384 |
| [1753](https://github.com/HeidiSQL/HeidiSQL/issues/1753) | 自動完成與別名 | main.pas L6806 |
