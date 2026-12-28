# CodeCards Studio v2.8.0

Ubuntu 22.04 / 24.04 x86-64 隨附獨立的 CPython 3.12、SQLite / FTS5、OpenSSL、Git、SSH、三套解析器與離線檢索套件。安裝、啟動和建卡不依賴系統 Python，無須 sudo、pip 或外部網路。請使用允許執行程式的家目錄並預留 2 GiB。升級前請備份工作區並停止舊服務。

- 從 [GitHub main](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 安裝，解壓後在 codecards-main 目錄執行 `sh offline/install.sh`。分檔會自動核對並合併。
- 從 Release 安裝，核對 SHA256SUMS.txt 後，將 Ubuntu ZIP 解壓至空目錄並在其中執行 `sh install.sh`。
- Mac 沿用 Python 3.9+ 與 Git，直接執行 `python3 -I CodeCards-2.8.0-Mac.zip`。Apple Silicon 首次建置外部解析器需 Apple 開發工具與原生 FPC。Intel Mac 僅支援內建解析器。Mac 版未經 Apple 公證。

~~~sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

[安裝首頁](https://weizhe0422.github.io/codecards/) · [操作指南](https://github.com/weizhe0422/codecards/blob/main/GUIDE.md)
