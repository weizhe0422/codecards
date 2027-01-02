# CodeCards PR #5 第一輪審查

2027-01-02 · [PR #5](https://github.com/weizhe0422/codecards/pull/5) · [86b85bf](https://github.com/weizhe0422/codecards/commit/86b85bfeb8934884e6e79154bca2e5de1e6d28f6) · [基準 0e46190](https://github.com/weizhe0422/codecards/commit/0e46190b4ee0eb72b850dd6adc06522801b4c91e) · [GitHub CI 通過](https://github.com/weizhe0422/codecards/actions/runs/53274174916)

**建議修正後再合併。** 既有八種標題與元件歸屬測試已通過。新發現集中在搜尋比對與前 20 筆的排序。下列重現透過臨時 Git 專案和實際團隊工作區執行，未變更產品或提交 GitHub 評論。

## P1　不同標題被標成相同，指定方法可能被排除

[前處理 dfm.py](https://github.com/weizhe0422/codecards/blob/86b85bfeb8934884e6e79154bca2e5de1e6d28f6/Layer1/dfm.py#L228-L231) 移除括號內單一英數字、全字串中的小數點與冒號等，且會先移除部分 & 字串。[排名 team.py](https://github.com/weizhe0422/codecards/blob/86b85bfeb8934884e6e79154bca2e5de1e6d28f6/Layer1/team.py#L49-L61) 和 [標題證據](https://github.com/weizhe0422/codecards/blob/86b85bfeb8934884e6e79154bca2e5de1e6d28f6/Layer1/team.py#L98-L116) 都用相同的寬鬆比對判定完全相同。

- 搜尋「機台(1)」會把「機台(2)」列為相同。兩者的原始標題與方法歸屬正確，但錯誤的「表單標題相同」會出現在畫面上，另一台機台甚至可能排第一。Node 載入實際 Hub 畫面函式與實際搜尋結果重現，見 logs/render.log。
- 「版本1.0」與「版本10」、「安裝(A)」與「安裝(B)」也被混用。搜尋「R」會把原始標題「R&&D」標成相同。
- 30 個不同的「分站」按鈕用括號內 A 到 Z 與 1 到 4 區分。逐一查詢完整標題，只有 20 個指定方法出現在前 20 筆，僅 1 個排第一。遺漏哪幾個會受同分排序影響。這是刻意設計的邊界案例，不能外推為實際 ERP 命中率。

**驗收**　先比較可見完整標題，保留業務編號、括號內的識別字、小數點及跳脫的 &。明確的快捷鍵與顯示格式另做處理。既有「查 詢」「查詢(&Q)」「查詢(F3)」仍要能以「查詢」找到。寬鬆別名只作次要候選，勿標成完全相同。30 個不同的分站標題都應優先找到自己的方法，且不得把別站標成相同。

## P2　文件標題部分符合時，可能擠掉唯一精確的按鈕

[team.py 的 linked 與前 20 筆限制](https://github.com/weizhe0422/codecards/blob/86b85bfeb8934884e6e79154bca2e5de1e6d28f6/Layer1/team.py#L52-L61) 會優先排入所有標題含關鍵字的文件所連結的卡片，數量沒有上限。文件排序本來就優先，這個 PR 尚未處理這個邊界。

實測「查詢批號」只有一個完全相符的按鈕，原本找到 TScreen6.One。用文件對應 CSV 加入 20 份名稱為「查詢批號操作說明0」至「查詢批號操作說明19」的文件，均連至其他卡片。重查後前 20 筆全是文件指向的卡片，按鈕方法消失。見 logs/edges.log。

**驗收**　區分文件完全相符與部分相符，為完全相符的按鈕保留位置，先去重再截斷。保留原有精確資料表名稱及文件查詢測試，新增 20 份部分相符文件的回歸。

## ERP 驗證數字的讀法

[check_captions.py](https://github.com/weizhe0422/codecards/blob/86b85bfeb8934884e6e79154bca2e5de1e6d28f6/tools/check_captions.py#L153-L175) 用標題彙總多個可能的方法，found 只需任一同名方法出現。比對時使用空的文件清單，無法發現 P2。腳本沒有直接輸出「指定按鈕的方法命中數」。建議補上以表單路徑、元件與綁定事件識別指定方法的 Top 1、Top 20，另列實際有掛載文件時的查詢結果。

| 60 個合成按鈕的分組 | 找到任一同標題方法 | 指定方法進前 20 | 指定方法排第一 |
|---|---:|---:|---:|
| 30 個都叫「查詢」 | 30/30 | 20/30 | 1/30 |
| 30 個不同的「分站」標題 | 20/30 | 20/30 | 1/30 |

PR 的工具判定這 60 條綁定全對。第一組顯示同名時的統計差異，第二組重現 P1。見 logs/metric.log。

PR 作者報告的 ERP 樣本中，2,144 個中文標題有 2,137 個在前 20 筆找到至少一個同標題方法，1,361 個找到指定按鈕的方法。PR 沒有附 ERP 倉庫網址或版本，本輪未獨立核實 ERP 數據或 81 個公開專案結果。二進位 DFM、動態標題、Action、繼承事件與無名元件造成的既有綁定缺失也不應納入「完整修正」的結論。

## 已通過的範圍

- [上輪驗收腳本](https://github.com/weizhe0422/codecards/tree/b0bd5812864d0470d678e752ca7fd7a1857ead3e/reviews/pr-3-4) 的八種 Caption，從基準 2/8 到本次 8/8。引號、十進位、十六進位、混寫、跨行均可查到。逐字原文搜尋只命中兩個直接寫出的標題。父容器、兄弟按鈕、未綁定按鈕的防誤連案例通過。
- 使用實際基準版建索引，保留原工作區與相同的 Roslyn 路徑，換成 PR #5 後不提交新程式就同步。兩個檔案都沿用快取，舊快照內容不變。新快照除 ui_label 外的建卡結果一致，保留 LOT_T，且顯示正確 DFM 第 4–5 行及字碼原文。
- 新增 15 項 test_captions 測試通過。765 個固定案例、676 項表格檢查零差異、零遺漏、零多報。GitHub CI 的瀏覽器步驟通過。本機 Chromium 執行檔缺失，本輪本機以 Node 測試畫面輸出，未執行真實瀏覽器操作。

## 重現與修正後驗收

在本包解壓後的目錄執行。將 PR 與 BASE 設為各自的原始碼根目錄。使用 Python 3.12、Git 與 Node。腳本會在暫存資料夾建立測試倉庫。

```bash
export PYTHONPATH="$PR/Layer1"
export CODECARDS_ROSLYN="$PR/Layer1/.runtime/roslyn/CodeCards.Roslyn"
python3 -B edges.py
python3 -B render.py
python3 -B metric.py
python3 -B resync.py "$BASE/Layer1" "$PR/Layer1"
```

預設輸出觀察結果。修正後，以下兩項應由失敗轉為通過，並再次核對 metric.py 的不同分站測試達到 30/30。

```bash
python3 -B edges.py --strict
python3 -B render.py --strict
```

## 全套測試紀錄

本機以 Linux 離線執行環境分六組執行 35 個模組，共 54 + 36 + 78 + 78 + 78 + 118 = 442 項。初跑時 test_discovery 的 test_real_repos 等待逾時，單獨與整組重跑均通過。test_pilot 的離線模型測試初跑略過，使用 v6.2.0 離線包的模型在相同 PR 原始碼補跑通過。442 項在含重跑後都有通過紀錄。這個數字不包含新寫的審查測試，edges.py、render.py 的 --strict 仍失敗。

logs 內第 1 組（從 0 編號）使用 repeat1.log 重跑紀錄，兩個補測另見 discovery.log 與 pilot.log。基準與本版的上輪腳本分別見 baseline.log、captions.log 及 ownership.log。新反例詳見 edges.log、render.log、metric.log 與 strict-*.log。
