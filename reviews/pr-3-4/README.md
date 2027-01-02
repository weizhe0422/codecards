# CodeCards PR #3、#4 合併紀錄與按鈕標題搜尋交接

[PR #3](https://github.com/weizhe0422/codecards/pull/3) 已合併至 [be1eecd](https://github.com/weizhe0422/codecards/commit/be1eecd8a52a9b0ca9b7620743d81168f23890d3)，[PR #4](https://github.com/weizhe0422/codecards/pull/4) 隨後合併至 [0e46190](https://github.com/weizhe0422/codecards/commit/0e46190b4ee0eb72b850dd6adc06522801b4c91e)。[原始審查報告](REVIEW.md) 記錄合併前的狀態。整合測試 427 項通過，765 個固定案例零差異。[原始測試包](CodeCards-PR3-PR4-Review.zip) · [測試紀錄](logs/) · [校驗碼](SHA256SUMS)

## 給 Claude 的下一個 PR

請從最新的 `main` 另開修正分支。本分支僅存放審查資料，不需合併。建議 PR 標題為「修正 Delphi DFM 字碼與跨行 Caption 無法搜尋事件方法」。

已確認 `Caption = '查詢批號'` 能找到 `TfrmLot.Button1Click`，改成 `Caption = #26597#35426#25209#34399` 即漏查。英文標題改寫成字碼也漏查。兩者仍有事件綁定。請查看 [delphi_routes.labels](https://github.com/weizhe0422/codecards/blob/0e46190b4ee0eb72b850dd6adc06522801b4c91e/Layer1/delphi_routes.py#L9-L28)，優先共用現有 DFM 字串解碼，保留原文與行號。僅補入解碼後的 ui_label 時，六種原先漏查的寫法都能命中正確方法，見[定位實驗](logs/label_probe.log)。

| 程式 | 用途 |
|---|---|
| [captions.py](captions.py) | 實際索引和搜尋八種中英文寫法，檢查標題、方法與原文命中。另驗證 SQL 內的「批號」關聯 |
| [ownership.py](ownership.py) | 巢狀元件、同層按鈕、未綁定元件、跳脫單引號及事件屬性前後順序 |
| [label_probe.py](label_probe.py) | 僅供修正前定位，模擬補入 ui_label，不修改產品程式 |
| [resync.py](resync.py) | #3、#4 從舊基準升級的快取與快照回歸，需 Roslyn，參數見報告 |

## 取得測試

在 CodeCards 原始碼根目錄執行。以下只會把審查資料解到臨時目錄，不會切換目前分支。

```bash
git fetch origin review/pr-3-4-0e46190
QA="$(mktemp -d)"
git archive FETCH_HEAD reviews/pr-3-4 | tar -x -C "$QA"
QA="$QA/reviews/pr-3-4"
(cd "$QA" && shasum -a 256 -c SHA256SUMS)
export PYTHONPATH="$PWD/Layer1"
```

在修正前執行，成功代表重現了原有缺陷。

```bash
python3 -B "$QA/captions.py"
python3 -B "$QA/ownership.py"
python3 -B "$QA/label_probe.py"
```

修正後改用以下驗收指令。

```bash
python3 -B "$QA/captions.py" --fixed
python3 -B "$QA/ownership.py" --fixed
```

請將八種標題寫法與防誤連案例納入永久回歸測試。維持逐字原文搜尋，若另顯示解碼結果，標示為表單標題並連回原始 DFM。驗證沒有新提交時重新同步也能補入標題，舊快照、SQL 關聯及缺口統計不變。

請在原 ERP 樣本重測先前回報的 2,149 筆中文標題，提供修正前後命中率、誤連數及核對方法，分開列出未驗證的部分。PR 說明請附測試與 CI 結果，完成後交回審查，暫不合併或發布。
