# 從批號查詢追到資料表

這個範例只用於靜態分析。所有名稱、表格和規則均為合成資料，不需連線到 Oracle。先設定 CODECARDS_ROSLYN 為安裝包內 Roslyn 執行檔的完整路徑，在解壓縮後的原始碼根目錄執行下列命令。輸出目錄須為新目錄。

~~~sh
python3 -EsB Layer1/build_cards.py --source examples/lot-trace --config examples/lot-trace-settings.json --out LotTrace --cards-only
~~~

開啟 LotTrace/Cards.html，展開「知識卡與建卡稽核」。

| 查詢 | 檢查項目 |
|---|---|
| ZX_LOT_EVT | C# 的 EventTable 回傳兩種表名。QUERY 卡保留 history 分支，資料卡還包含 Delphi 查詢使用的位置。 |
| Q.Open | 同一元件用兩次 SQL.Add 組成 JOIN，回查 TLookupForm.btnFindClick 及 DFM 按鈕。 |
| ARCHIVE.N | 從欄位關聯 VALUE_TO 回查 V_LOT.QTY，沿 CATALOG_SOURCE 找到 PROD.LOT.QTY。 |
| E_NO_LOT | 追到 PL/SQL 條件、例外處理和交易邊界。 |
| LotMode | 追到 App.config 設定鍵及使用位置。 |
| OPTIONAL_QUEUE | 未登錄的 LoadRecords 保留為候選查詢，不建立已確認的資料表讀取關聯。 |

示範刻意保留未登錄的元件、跨行 SQL 和帶歧義的欄位。稽核頁的詞彙訊號行和還原後的查詢不是一對一，需逐筆核對。
