# Delphi DFM 無名元件事件歸屬審查

**P1 · 建議另開 PR #6。** [五個測試案例在同一個 Python 檔](test_dfm_unnamed.py)。這個分支只供取用審查資料，請勿合併。請在獨立修正分支實作，PR #5 仍分開處理標題搜尋排序。

[main 0e46190 實測](logs/main-0e46190.log) 和 [PR #5 86b85bf 實測](logs/pr5-86b85bf.log) 都是 1 項通過、4 項失敗。下列結果來自合成表單，沒有推估 ERP 受影響的規模。

## 五個案例

| 測試方法 | 情境 | 修正前觀察 |
|---|---|---|
| `test_named_control` | B1 與 B2 都有名稱 | 通過。兩個事件正確連到 TfrmLot.One 與 TfrmLot.Two |
| `test_unnamed_first` | 無名按鈕在 B2 前 | 後續目標錯變為 TButton.Two，「設備確認」漏查 |
| `test_unnamed_nested` | 無名按鈕在面板內，B2 在面板外 | 無名事件被記成 TfrmLot.P.OnClick，B2 失去正確綁定 |
| `test_unnamed_last` | B2 在無名按鈕前 | B2 綁定正常，但無名事件被記成表單本身的 TfrmLot.OnClick |
| `test_same_method_name_on_component` | B2 的類別 TDeviceButton 也宣告 Two | 「設備確認」誤連到 TDeviceButton.Two，缺口清單仍為空 |

**最重要的驗收條件**　無論按鈕類別是否也有同名方法，`TfrmLot.B2.OnClick` 都應連到 `TfrmLot.Two`。無名按鈕的「查詢批號」應連到 `TfrmLot.One`，且不能借用表單或面板的事件名稱。即使兩個標題都搜得到，也要檢查事件歸屬及實際方法。

## 原因與修正範圍

[delphi.py 的 _OBJECT](https://github.com/weizhe0422/codecards/blob/0e46190b4ee0eb72b850dd6adc06522801b4c91e/Layer1/delphi.py#L24-L25) 只接受具有名稱與冒號的宣告。[事件解析 _form](https://github.com/weizhe0422/codecards/blob/0e46190b4ee0eb72b850dd6adc06522801b4c91e/Layer1/delphi.py#L59-L87) 遇到 `object TButton` 時沒有記錄這層元件，後面的 `end` 卻會移除上一層。下一個具名元件可能被當成表單根節點。若錯誤目標恰好存在，就會成功連到錯誤程式。

1. 讓有名與無名元件都正確進出堆疊，維持根表單類別，區分集合 item。替無名元件提供可追溯、互不衝突的事件識別，保留檔案及行號。
2. 確認後續同層、巢狀及跨容器的事件都能回到正確的表單方法。無法唯一判定目標時記錄缺口，禁止猜測性誤連。
3. [逐檔快取](https://github.com/weizhe0422/codecards/blob/0e46190b4ee0eb72b850dd6adc06522801b4c91e/Layer1/hub_index.py#L270-L279) 會重用先前的解析結果。請更新相關快取版本，驗證舊工作區沒有新提交時重新同步也會重算，舊快照維持原值。
4. 請納入永久回歸，重測原 ERP 和公開專案，列出修復的誤連、補回的事件、卡片與缺口差異。另建議補上多個同類無名元件與無法唯一判定目標的案例。這些額外驗證不在五個原始案例內。

## 重現與交接

在要測試的 CodeCards 原始碼根目錄執行。只取出測試，不會切換目前分支。使用 Python 3.12 和 Git，測試會呼叫專案的 test_form_sql 輔助函式。

```bash
git fetch origin review/pr-6-dfm-unnamed
QA="$(mktemp -d)"
git show FETCH_HEAD:reviews/pr-6/test_dfm_unnamed.py > "$QA/test_dfm_unnamed.py"
PYTHONPATH="$PWD/Layer1" python3 -Bu "$QA/test_dfm_unnamed.py"
```

**注意 PR #5 的相依性。** 原始五例同時檢查 binding 與 ui_label。基準版 main 也缺少無名元件的標題擷取，PR #5 已能擷取該標題，但事件身分仍有誤。請保留原始斷言。若 PR #6 從尚未包含 PR #5 的 main 分出，請分別報告事件歸屬的結果，並用臨時整合版本驗證五例全部通過，無需先合併 PR #5。完成後請附 CI 與回歸結果交回審查。
