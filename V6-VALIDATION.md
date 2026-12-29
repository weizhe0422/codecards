# CodeCards Studio 6.0.0 驗證紀錄

2026 年 12 月 29 日，Linux x86-64。以 v5.1.0 的程式與離線依賴為基礎，重新編譯 Roslyn 輔助程式，並產生兩個作業系統的安裝包。

## 先試批號查詢

離線範例使用合成程式碼。開啟[批號查詢示範](https://weizhe0422.github.io/codecards/lot-trace.html) 搜尋 ZX_LOT_EVT，再展開「知識卡與建卡稽核」。查看 C# 動態表名、Delphi 元件和 PL/SQL 欄位寫入。完整重現步驟在 [examples/README.md](examples/README.md)。

- Mac 使用 CodeCards-6.0.0-Mac.zip，執行 `python3 -I CodeCards-6.0.0-Mac.zip`。需 Python 3.9 以上及 Git。
- Ubuntu x86-64 可在本目錄執行 `sh offline/install.sh`，或解壓縮 Ubuntu ZIP 後執行 `sh install.sh`。
- 請先停止目前服務並備份工作區。舊快照保留原結果，需用新版重新分析並匯入，或重新索引 Git。
- 中文和英文說明在 GUIDE.md 和 GUIDE.en.md。本機網站預覽在 docs/index.html 和 docs/en/index.html。安裝包及校驗碼請見 [v6.0.0 正式版](https://github.com/weizhe0422/codecards/releases/tag/v6.0.0)。

## 驗證結果

| 範圍 | 結果 | 證據與重現方式 |
|---|---|---|
| 最終 Ubuntu ZIP 內容 | 218 項通過，無跳過 | 從 ZIP 解壓應用程式、原生解析器、Roslyn、模型，在 Linux 主機以 Python 3.12 執行完整 unittest。 |
| 離線安裝 | 通過 | 實際執行 5.1.0 → 6.0.0 → 5.1.0 → 6.0.0。重新安裝後，workspace.json 摘要相同。使用套件內執行環境通過 test_v6、test_polyglot 共 15 項，以及 FlowMap JS 和離線 ONNX 檢查。 |
| SQL | 57 案通過 | 19 組預期讀寫集合各以 C#、Delphi、PL/SQL 驗證。另測跨方法條件回傳、同一行多方法、繼承與多載、未知元件、同義詞、欄位、例外和交易。 |
| 批次 Git | 500 / 500 完成 | tools/test_fleet.py 建立 500 個不同提交的合成專案，共 3,500 張團隊索引卡。抽查五個專案，均可由錯誤卡追到資料庫程序、Delphi 方法及按鈕。 |
| 瀏覽與文件 | 通過程式檢查 | 中英文網站、文件、安裝檔摘要與相對連結一致。Node 驗證兩種語言的示範資料、搜尋、卡片跳轉與稽核切換。 |
| Mac | 通過靜態檢查 | 驗證 ARM64 和 x86-64 啟動檔、原生執行環境、可攜式 .NET 10 程式集與檔案清單。兩個平台的 Roslyn 輔助程式與 Linux 實測版本逐位元相符。 |

## 跨平台驗證

[SQL 與瀏覽器測試](https://github.com/weizhe0422/codecards/actions/runs/52554983810) 從原始碼編譯 Roslyn，比對 57 組輸出，再由瀏覽器操作 Studio、離線卡片、流程圖及團隊工作區。

[安裝包和網站測試](https://github.com/weizhe0422/codecards/actions/runs/52555334785) 使用同一組 ZIP。Ubuntu 22.04 及 24.04 的容器會關閉外網並使用非特權帳號。macOS 15 檢查 5.1.0 升級、設定保留與回復。官網在四種畫面寬度測試中英文切換。各項結果可在工作紀錄中核對。

## 複驗

在已安裝的版本目錄，使用其 Python 執行環境執行以下命令。

~~~sh
python3 -EsB -m unittest -v test_v6 test_sql51
python3 -EsB -m unittest -v
node test_atlas.js
~~~

在原始碼根目錄執行下列命令。完整驗證安裝包時，將兩個平台的 ZIP 和 docs/SHA256SUMS.txt 置於 dist 目錄。執行 SQL 示範比對前先指定 CODECARDS_ROSLYN。Node 只用於測試。

~~~sh
python3 -IB tools/check_packages6.py
python3 -IB tools/check_release.py
python3 -IB tools/sql_tour.py
node tools/test_knowledge_ui.js
python3 -IB tools/test_fleet.py
~~~

## 驗證邊界

此表記錄發版前的 Linux 本機測試。各平台的額外驗證紀錄請見 [GitHub Actions](https://github.com/weizhe0422/codecards/actions)。案例只分析合成原始碼，未連接實際 Oracle。動態名稱、缺少的組件、不同環境與多層查詢欄位仍可能有缺口。請分開解讀 SQL 訊號行與實際呼叫點的比率，並以獨立案例量測實際召回率。
