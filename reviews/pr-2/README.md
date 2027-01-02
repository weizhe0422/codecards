# CodeCards PR #2 審查資料

本分支保留 [PR #2](https://github.com/weizhe0422/codecards/pull/2) 在 `55e6145` 的受審程式碼，另附兩輪報告及重現資料。請以第二輪結論為準。修正請提交至原 PR 分支，無須合併本資料分支。

| 版本 | 報告 | 完整測試與紀錄 |
|---|---|---|
| 第二輪 55e6145 | [中文報告](55e6145.md) | [CodeCards-PR2-Review-55e6145.zip](CodeCards-PR2-Review-55e6145.zip) |
| 第一輪 0a33fe4 | [中文報告](0a33fe4.md) | [CodeCards-PR2-Review-0a33fe4.zip](CodeCards-PR2-Review-0a33fe4.zip) |

## 待驗收項目

- **P1**　資料表名稱中含 0x08、0x1A、0x1B 或 0x7F 時，Delphi、PL/SQL、C# 仍會建立截短的表名關聯。請保留後續正常語句，並將不確定的表名列為未解析。[候選規則實驗](probe_controls.py) 只在測試程序中生效。
- **P2**　同一系統連續同步兩次，再取消較新的等候工作，總覽會漏掉仍在執行的第一筆工作。[500 系統測試](fleet500.py) 和 [前端輸出檢查](render_checks.py) 可重現。

## 快速重跑

在含有本資料夾的儲存庫根目錄執行，請使用 Linux、Python 3.12、Git 及可執行的 CodeCards Roslyn。若已在 Layer1/.runtime/roslyn 安裝，無須另設 CODECARDS_ROSLYN。

```bash
export PYTHONPATH="$PWD/Layer1"
python3 -B reviews/pr-2/test_followup.py
```

原提交預期兩個測試方法失敗，合計 12 個控制字元子案例及 1 個總覽案例。修正後應全部通過。另見 [失敗紀錄](red.log)、[總覽按鈕輸出](render.log) 與 [ZIP 校驗碼](SHA256SUMS)。兩輪完整報告中的命令以解壓後的目錄為準。

若正在原 PR 分支上開發，可以只取出測試資料，不必切換分支。

```bash
git fetch origin review/pr-2-55e6145
QA="$(mktemp -d)"
git archive FETCH_HEAD reviews/pr-2 | tar -x -C "$QA"
PYTHONPATH="$PWD/Layer1" python3 -B "$QA/reviews/pr-2/test_followup.py"
```
