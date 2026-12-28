# CodeCards Studio v2.8.1

## 地端 LLM 驗證

在「工作區設定 → 地端模型 → 設定並測試 LLM」輸入內網 OpenAI 相容的完整 Chat Completions URL、模型 ID，選擇 A 或 B，填入金鑰本身。只輸入值，不要附標頭。兩種方式擇一，不會自動改用另一種重試。

- A（預設）送出 `Authorization: Bearer <token>`。
- B 送出 `api-key: <token>`。
- 若端點不用驗證，可留空。請優先使用 HTTPS，可填入主機上的 CA 檔案絕對路徑。測試只送 JSON 格式檢查，不送程式碼。通過後重新載入已開啟的分析頁面。
- 補卡、語意卡、規則庫和工單擴詞共用設定。金鑰只在服務記憶體，重啟服務或更換驗證方式、URL、HTTP 選項或 CA 後需重填。選擇不沿用金鑰並留空儲存即可清除。
- 公用 SQL 元件探索使用獨立的環境設定，`CODECARDS_AUTH_MODE` 可為 `bearer` 或 `api-key`，金鑰由 `CODECARDS_KEY` 提供。請參閱 Layer1/DISCOVERY.md。

## 安裝與升級

Ubuntu 22.04 / 24.04 x86-64 隨附獨立的 CPython 3.12、SQLite / FTS5、OpenSSL、Git、SSH、三套解析器與離線檢索套件。安裝、啟動和建卡不依賴系統 Python，無須 sudo、pip 或外部網路。請使用允許執行程式的家目錄並預留 2 GiB。升級前請備份工作區並停止舊服務。

- 從 [GitHub main](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip) 安裝，解壓後在 codecards-main 目錄執行 `sh offline/install.sh`。分檔會自動核對並合併。
- 從 Release 安裝，核對 SHA256SUMS.txt 後，將 Ubuntu ZIP 解壓至空目錄並在其中執行 `sh install.sh`。
- Mac 沿用 Python 3.9+ 與 Git，直接執行 `python3 -I CodeCards-2.8.1-Mac.zip`。Apple Silicon 首次建置外部解析器需 Apple 開發工具與原生 FPC。Intel Mac 僅支援內建解析器。Mac 版未經 Apple 公證。

~~~sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

[安裝首頁](https://weizhe0422.github.io/codecards/) · [操作指南](https://github.com/weizhe0422/codecards/blob/main/GUIDE.md)
