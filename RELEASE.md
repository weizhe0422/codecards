# CodeCards Studio v2.7.1

- 改用虛構的圖書預約與跨站點借閱範例，重新建立示範卡片、流程圖與離線資料。保留既有工作區格式。
- 從卡片及工單檢索結果開啟互動流程圖。可查看上游、下游、靜態關聯及候選關聯。
- 新任務在清除 clone 前核對 Git 片段。支援必要路徑檢查、離線 HTML、SVG、證據 JSON 與 Archify Workflow JSON。
- macOS 與 Ubuntu 使用同一條 curl 指令。封閉環境請下載對應的 Mac.zip 或 Ubuntu.zip 安裝包及 SHA256SUMS.txt。請勿使用 GitHub 自動產生的 Source code ZIP 安裝。

[安裝與範例](https://weizhe0422.github.io/codecards/) · [檢視原始碼](https://github.com/weizhe0422/codecards/tree/v2.7.1)

系統需有 Python 3.9+ 與 Git。Ubuntu x86-64 建議 glibc 2.34+。Apple Silicon 首次啟用全部解析器需要事先備妥 Apple 開發工具與原生 FPC，已有通過校驗的版本可沿用。Intel Mac 僅提供內建解析器。離線神經檢索套件限 Linux x86-64 CPython 3.12。發行檔未經 Apple 公證。Mac 建置流程已模擬驗證，仍需實機驗收。
