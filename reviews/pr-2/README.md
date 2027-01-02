# CodeCards PR #2 第三輪審查與後續修正

[PR #2](https://github.com/weizhe0422/codecards/pull/2) 已合併到 [main 的 94fb99b](https://github.com/weizhe0422/codecards/commit/94fb99b643b6980618d55225af3332a32295f89d)。[第三輪中文報告](32a3d98.md) 記錄合併前的審查結果。[完整測試包](CodeCards-PR2-Review-32a3d98.zip) 保留原始測試、紀錄與校驗碼。[前兩輪資料](https://github.com/weizhe0422/codecards/tree/46bb5d350e5f8f83eb015089a36645812a88b25c/reviews/pr-2) 另存於先前的審查分支。

## 建議從最新 main 各開一個 PR

| 優先順序 | 修正範圍 | 重現測試 | 實驗差異檔 |
|---|---|---|---|
| P1 | Delphi DFM 的單獨 CR 使表名黏合，或令下一行被 SQL 註解吃掉 | [test_dfm_cr.py](test_dfm_cr.py) | [P1-dfm-cr.diff](P1-dfm-cr.diff) |
| P2 | 團隊總覽統計誤用前 250 筆預覽，導致缺口少算 | [count_gaps.py](count_gaps.py) | [P2-gap-count.diff](P2-gap-count.diff) |

[原始實驗差異檔](isolated-experiment.diff) 包含以上兩項變更。兩個單獨的 diff 分別取自同一實驗。這個分支只提供參考資料，不需合併。正式 PR 請將對應測試納入永久回歸套件。

## 取得資料並重現

在 CodeCards 儲存庫根目錄執行。需要 Linux、Git、Python 3.12。缺口統計測試需要可執行的 CodeCards Roslyn，若未安裝到 Layer1/.runtime/roslyn，請設定 CODECARDS_ROSLYN。

```bash
git fetch origin review/pr-2-32a3d98
QA="$(mktemp -d)"
git archive FETCH_HEAD reviews/pr-2 | tar -x -C "$QA"
QA="$QA/reviews/pr-2"
(cd "$QA" && sha256sum -c SHA256SUMS)
export PYTHONPATH="$PWD/Layer1"
python3 -B "$QA/test_dfm_cr.py"
python3 -B "$QA/count_gaps.py"
```

在原合併提交上兩項都應失敗，可分開執行。修正後再驗證以下條件。

- **P1**　20 個子案例全部通過，另跑 Layer1 的 test_form_sql。包含 #13、#$0D、#10、#13#10 與分行拼接的 CRLF。保留單行註解的換行語意，檢查行號及升級後快取。[原始失敗紀錄](logs/test_dfm_round3.log) · [實驗結果](logs/experiment_dfm.log) · [表單回歸](logs/experiment_form.log)
- **P2**　總覽在 249、250、251、300 筆邊界都符合完整去重數。只限制顯示筆數。請補測逐檔與完整建卡結果的重複項，並說明舊快照如何更新。[原始失敗紀錄](logs/verify_gaps_round3.log) · [實驗結果](logs/experiment_gaps.log)

原提交通過 423 項專案測試與 765 個 SQL 固定案例。差異檔只在隔離副本驗證過上述針對性測試，各修正 PR 仍需完整驗證。probe_controls.py 和 render_checks.py 保留第二輪假設，驗證目前行為應使用 check_native.py 和 render_waiting.py。
