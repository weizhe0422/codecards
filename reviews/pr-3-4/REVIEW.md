# CodeCards PR #3、#4 審查與 Delphi 表單標題搜尋

2027-01-02 · 合併建議供維護者決策，未提交 GitHub Review，未合併或發布。

## 結論

兩個 PR 都建議合併。兩者共用基準 `94fb99b643b6980618d55225af3332a32295f89d`，變更檔案無交集。本機將兩個 PR 的檔案疊加到同一基準做整合驗證，沒有發現阻擋合併的回歸。表單標題漏查在基準版本即可重現，可另開 PR。

| PR | 審查提交與 CI | 獨立驗證 |
|---|---|---|
| [#3](https://github.com/weizhe0422/codecards/pull/3) | [4c797ad](https://github.com/weizhe0422/codecards/commit/4c797ad78ff79221120337502f2c57874008833d) · [CI 通過](https://github.com/weizhe0422/codecards/actions/runs/53261649403) | test_form_sql 26 項通過，另重播 20 個換行子案例全部通過 |
| [#4](https://github.com/weizhe0422/codecards/pull/4) | [40d8c26](https://github.com/weizhe0422/codecards/commit/40d8c26a40120211b37d558e3663990505093607) · [CI 通過](https://github.com/weizhe0422/codecards/actions/runs/53261650117) | test_team 17 項通過，另用 Roslyn 確認 249、250、251、300 筆缺口都顯示正確 |

- **#3**　[DFM 解碼](https://github.com/weizhe0422/codecards/blob/4c797ad78ff79221120337502f2c57874008833d/Layer1/dfm.py#L78-L118) 先串接同一項目的各行，再處理 CR、LF、CRLF，讓單獨的 CR 可以結束 SQL 單行註解、隔開表名和 WHERE。測試也涵蓋跨行 CRLF、字碼與控制字元破壞表名的情境。
- **#4**　[統計邏輯](https://github.com/weizhe0422/codecards/blob/40d8c26a40120211b37d558e3663990505093607/Layer1/team.py#L91-L153) 合併逐檔與系統的完整缺口，按檔案、行號、原因去重，再截取預覽。測試涵蓋跨來源重複項及無新提交的同步。第一次獨立測試誤載測試目錄外同名的 queue.py，改在獨立目錄重跑後通過，整合測試也通過。
- **升級實測**　用相同 Git 提交和工作區，先跑舊版，再切換至兩項修正並同步。3 個檔案全數沿用快取，第二個快照把 LOT_TWHERE 更正為 LOT_T，缺口從 250 更正為 300，預覽仍為 250。舊快照不變。升級後請排程同步，解讀跨版本趨勢時標記計數方式變更。
- **整合結果**　Linux 離線執行環境含 Roslyn，34 個測試模組分四組，128 + 107 + 101 + 91 = 427 項全數通過，無略過。765 個固定案例含 758 個相異輸入、676 項資料表檢查，零差異、零遺漏、零多報。未重跑 Claude 的公開專案全集、168 萬行壓力測試或 ERP 統計。501 段 SQL 與 2,149／2,236 筆標題屬原報告數字。

## 下一個 PR 建議處理文字 DFM 的 Caption

合成專案中每次只改一個按鈕的 Caption，固定綁定 TfrmLot.Button1Click。基準與整合版結果相同。DFM SQL 內 `#25209#34399` 可正確產生「批號」資料表的 READS 關聯，沒有證據需要更改 SQL 中文解碼。

| Caption 寫法 | 查詢 | 事件綁定 | 方法卡片 | 原文字串命中 |
|---|---|---:|---:|---:|
| 單引號英文 | Release Hold | 1 | 1 | 1 |
| 單引號中文，CP950 | 查詢批號 | 1 | 1 | 1 |
| 中文十進位 `#26597#35426#25209#34399` | 查詢批號 | 1 | 0 | 0 |
| 英文十進位 | Release Hold | 1 | 0 | 0 |
| 中文十六進位 | 查詢批號 | 1 | 0 | 0 |
| `'查詢'#25209#34399` | 查詢批號 | 1 | 0 | 0 |
| 中文字碼跨行串接 | 查詢批號 | 1 | 0 | 0 |
| 英文單引號跨行串接 | Release Hold | 1 | 0 | 0 |

[delphi_routes.labels](https://github.com/weizhe0422/codecards/blob/94fb99b643b6980618d55225af3332a32295f89d/Layer1/delphi_routes.py#L9-L28) 僅接受整行單引號字串，導致六個案例有 binding 卻沒有 ui_label。另用 label_probe.py 將這六個值交給現有 DFM 解碼函式，僅在記憶體補入 ui_label，通過卡片規格檢查後送入現有排序器，六例均命中正確方法。這是定位實驗，未修改產品程式。

### 給 Claude 的驗收條件

1. 共用 DFM 文字解碼，支援十進位、十六進位、單引號跳脫、混寫及跨行。在元件邊界停止，避免把下一個屬性當成標題。保留原始檔案與行號。
2. 只把標題交給同一元件已綁定的事件。父容器、兄弟按鈕和未綁定按鈕的標題不得誤連。測試 Caption 在 OnClick 前、後兩種位置。
3. 用畫面文字可查到對應方法。原文搜尋維持逐字匹配，若要顯示解碼後的結果，請另標為「表單標題」並連回 DFM 原文。無須改動 SQL 編碼判定。
4. 無新提交重新同步也應補上標題。檢查舊快照不被改寫，既有 SQL 關聯及缺口統計保持一致。請將成功與防誤連案例納入永久測試。

## 重現

使用有 Git、Python 3.11 以上、CodeCards 解析器的環境。以下變數指向本機的基準版與整合版原始碼根目錄，從本包解壓後的目錄執行。resync.py 需可用的 Roslyn，必要時設定 CODECARDS_ROSLYN 指向執行檔。測試使用臨時 Git 倉庫。

```bash
export PYTHONPATH="$BOTH/Layer1"
python3 -B captions.py
python3 -B ownership.py
python3 -B label_probe.py
python3 -B resync.py "$BASE/Layer1" "$BOTH/Layer1"
```

前兩個程式預設確認缺陷仍可重現，標題 PR 完成後改用以下兩條驗收。label_probe.py 是修正前的定位實驗，無須在修正後重跑。

```bash
PYTHONPATH="$FIXED/Layer1" python3 -B captions.py --fixed
PYTHONPATH="$FIXED/Layer1" python3 -B ownership.py --fixed
```

logs 內含回放紀錄、整合測試模組清單與各組結果。上輪兩支重播腳本 test_dfm_cr.py 與 count_gaps.py 可由 [PR #2 第三輪審查](https://github.com/weizhe0422/codecards/pull/2#issuecomment-8300396667) 取得。固定案例使用專案內的 tools/count_fixed.py，以整合版作為測試定義及引擎並加上 --gate。
