# CodeCards Studio v2.7.2

- Studio 登入頁、工作台、卡片、流程圖、解析報告和工單工具統一使用官網雙卡標誌與淺色配色。原始碼區保留深藍底。
- 同步更新離線示範與匯出的報表。舊版匯出的獨立 HTML 會保留原有樣式。
- 更新前請備份工作區並停止舊版服務，再執行官網安裝指令或使用對應平台的 ZIP。安裝器沿用原工作區，支援 --undo。
- macOS 與 Ubuntu 使用同一條 curl 指令。封閉環境請下載對應的 Mac.zip 或 Ubuntu.zip 安裝包及 SHA256SUMS.txt。請勿使用 GitHub 自動產生的 Source code ZIP 安裝。

[安裝與範例](https://weizhe0422.github.io/codecards/) · [檢視原始碼](https://github.com/weizhe0422/codecards/tree/v2.7.2)

系統需有 Python 3.9+ 與 Git。Ubuntu x86-64 建議 glibc 2.34+。Apple Silicon 首次啟用全部解析器需要事先備妥 Apple 開發工具與原生 FPC，已有通過校驗的版本可沿用。Intel Mac 僅提供內建解析器。離線神經檢索套件限 Linux x86-64 CPython 3.12。發行檔未經 Apple 公證。Mac 建置流程已模擬驗證，仍需實機驗收。
