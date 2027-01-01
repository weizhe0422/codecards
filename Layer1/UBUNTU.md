# CodeCards Studio 6.2.0｜Ubuntu 封閉網路

**團隊匯入**　先升級工作區，再更新 Studio。一般卡片採 1.1.0，含 view、trigger、component 的卡片採 1.2.0。舊版工具的相容匯出見 CARD_SPEC.md。

**6.2 升級**　先備份並停止舊版。重新分析並匯入固定快照，或對 Git 分支重新索引，才能使用知識卡、稽核、C# SQL 報告及全文搜尋。自訂 CODECARDS_ROSLYN 請改用 6.0 執行檔。結果 ZIP、離線 HTML、團隊索引保留完整已索引原始碼。請依權限分享。

Ubuntu 22.04 / 24.04 x86-64 請用內附的 Python、SQLite、OpenSSL、Git 與 Roslyn。先停止舊服務並備份工作區。在原始碼 ZIP 解壓後的 codecards-main 目錄執行下列指令。保留整個 offline 目錄，四個分卷由安裝器核對後合併。

~~~sh
sh offline/install.sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

若拿到的是單一 Ubuntu Release ZIP，請解壓至空目錄，第一行改用 `sh install.sh`。不需 sudo、pip 或系統 Python。詳見 [安裝說明](INSTALL.md) 與[團隊工作區操作指南](https://github.com/weizhe0422/codecards/blob/main/GUIDE.md)。

## 歷史版本的進階工具

以下保留 2.6 及更早版本的開發用指令。僅適用於已準備好主機 Python 和依賴的原始碼環境。一般安裝請使用上方 `codecards` 命令。

新版請先看 INSTALL.md。以下保留歷版功能說明。進階建卡入口在工作台的「進階模式」，工單與模型工具在「工程工具」。開啟服務後請輸入終端顯示的登入碼。

請先閱讀 SEMANTIC.md。首頁新增「語意卡工作台」。不需模型即可建立三種卡片的靜態線索。要看六張卡片的模擬草稿及 17 題回歸結果，可直接用瀏覽器開啟 sem/demo.html。

2.4 新增選用的離線神經檢索、工程師回饋和跨專案盲測。神經檢索操作請見 PILOT.md。CPU 模型包限 Linux x86-64、CPython 3.12、glibc 2.34 以上及 libseccomp.so.2。原 2.3 搜尋仍為預設。

首頁新增「工單找程式」。使用已完成的建卡工作搜尋方法，搭配選用的地端模型。操作和 11 張工單實測見 RETRIEVAL.md。執行 sh Start-Ubuntu.sh --retrieve-test 即可離線重跑 Tree-sitter。

新增「工單案例庫」。請見 ISSUE_BENCH.md 或執行 sh Start-Ubuntu.sh --issue-bench 重建六個案例。舊的單張 #1557 測試仍保留。

本版可在首頁開啟「#1557 回歸實測」，切換兩個提交。以 sh Start-Ubuntu.sh --issue-1557 重新建卡及驗證。實測方法、結果、規格變更與限制見 ISSUE_1557.md。

先開啟 sample/Cards.html 體驗新版卡片工作台。由錯誤碼反查程式與資料、內建核對流程及紀錄保存方式請見 CARD_DESK.md。

新增 Parser Pattern Library。先讀 PATTERN_LIBRARY.md，或用 sh Start-Ubuntu.sh --practice 建立獨立的練習環境。
### 歷史版原始碼啟動方式

將 ZIP 解壓到可執行原生檔案的本機目錄，使用一般帳號。服務預設只監聽 127.0.0.1。若曾使用舊版，請先停止舊服務，解壓到新目錄。

```sh
cd Layer1
sh Start-Ubuntu.sh --check
sh Start-Ubuntu.sh --self-test
sh Start-Ubuntu.sh
```

前兩行檢查可在初次驗收時執行。平常只需要最後一個指令。終端會列出本機網址，預設自動打開瀏覽器。按 Ctrl+C 停止。請勿雙擊 index.html 或舊版離線報告來設定服務。

若 Ubuntu 沒有桌面，在主機執行以下指令。

```sh
sh Start-Ubuntu.sh --no-browser --port 8787
```

若網路政策允許 SSH 通道，在工作站執行下列指令並保留連線。將 user 和 ubuntu-host 改成實際帳號及主機。

```sh
ssh -N -L 127.0.0.1:8787:127.0.0.1:8787 user@ubuntu-host
```

工作站瀏覽器開啟 http://127.0.0.1:8787 。請使用相同的 Port 和 127.0.0.1，以符合本機 Host 驗證。Repo 路徑、模型 localhost 與 CA 路徑均以 Ubuntu 主機為準。這是單人本機工具，無多使用者驗證，避免在不受信任的共用主機或公開反向代理提供服務。

### 舊版主機需求與查核

- 建議以 Ubuntu 22.04 或 24.04 x86-64 試辦。外部 Parser 為 x86-64 ELF，兩者依賴 libc，符號版本最高 GLIBC_2.34。ARM、舊版 libc 及 noexec 掛載可能只可用內建 Parser。請以 --check 實測。啟動會核對兩個 Linux 執行檔的 SHA-256，必要時加上擁有者執行權限。
- 需已安裝 Python 3.9 以上，含 sqlite3、ssl，建議有 SQLite FTS5，另需 Git 和現代瀏覽器。無需 pip、Docker、外部 CDN、編譯器或網際網路。ZIP 不含 Python、Git、作業系統、模型伺服器及模型權重。缺少系統套件時請透過內部允許的管道準備。舊 Python 的相容性仍請執行自測。
- --self-test 在暫存目錄建立 Git Repo，使用本機虛擬模型 HTTP 回應測試傳輸與證據核對，需允許本機 loopback，不需外網或本地 LLM。若沒有 openssl 命令，額外的 TLS 測試會略過。這不評估模型推論品質。
- 本機 Repo 可完全離線掃描。遠端 Repo 必須能連內部 GitLab 且已設定非互動憑證。模型補卡需另有可連線的內部服務。介面使用本機資源，未設定模型仍可建卡與比較。
- 此次實測使用 Debian 13 x86-64。未在實體 Ubuntu 或私有網路上驗證。實際驗收請確認三個 Parser 都顯示 True，並以本地樣本核對 CA、金鑰、模型 JSON 格式與程式碼保存限制。

### 舊版設定與第一次分析

1. 按「工程工具」中的「地端 LLM 補卡」。使用 OpenAI 相容 Chat Completions 的完整 POST 網址，例如 http://127.0.0.1:11434/v1/chat/completions 或 https://llm.intra.example/v1/chat/completions 。範例只說明格式，請使用實際內部位址。請勿只填 /v1 或其他原生 API。
2. 填模型 ID、選填 Bearer 金鑰、選填 Ubuntu 上的 CA PEM/CRT 絕對路徑、單次逾時秒數。私有 CA 可使用系統已信任的根憑證或指定檔案。HTTPS 驗證憑證及主機名。送出前會檢查所有 DNS 位址，只接受 loopback、RFC1918 或 IPv6 ULA。若使用環境採用其他位址，這版會拒絕傳送。不使用環境代理、不跟隨重新導向。跨主機 HTTP 明文須自行明確啟用，建議使用 HTTPS。
3. 按「儲存並測試連線」。測試只要求回覆一個小型 JSON 物件。設定先儲存，測試失敗請核對網址、模型名稱、CA 或 API 權限。模型須接受 model、messages，使用 system 和 user 訊息，回傳非串流 choices[0].message.content 文字且內含有效 JSON。含思考過程、其他文字或超長輸出可能被拒收。測試通過後仍需試跑一段真實缺口。
4. 回「Git 分析」選「比較解析器」並勾三套，保留預設編譯符號，先按內建試跑。完成後按「LLM 補卡」。預期共 3 個共同缺口、9 行。也可在 Parser 報告開啟補卡頁。僅掃單套時，缺口意指該套未涵蓋的部分。
5. 先選 Fake.pas L10–13 展開「檢視送出內容與提示詞」。確認內網模型可接收這些內容後按「分析本段並產生草稿」。期望辨認初始化與結束處理。另兩段故意放入語法殘缺，建議只說明原因。回覆會因模型而不同。模型無法根據片段斷言 Parser 內部實際故障原因。
6. 可按「分析篩選中未處理的片段」逐段執行。請保留分頁。中止在本段完成後生效，失敗或關閉頁面時先前已完成的結果仍保留。重載後可繼續分析未處理片段。若特定片段始終無法通過驗證，請用檔名搜尋或逐筆處理其他片段。
7. 每段可採納或退回，退回後可改回待核對。重新分析會取代該段待核對草稿。開啟「Parser 改善建議」看原因、原文、改善方式和回歸測試。跨檔候選按同次掃描、語言及原因分組，重複語法會將名稱和字面值簡化為 ID、STR、N，列出出現於多個不同檔案的詞序和檔案數。僅為線索，沒有自動改寫 Parser 或執行模型輸出。
8. 匯出完整 JSON 含所有缺口和審核結果。匯出已採納卡片含 CODE、DATA 或 ERROR 草稿與 Git 證據。匯出回歸案例含採納片段、上下文、建議和預期卡片。建議工程師挑正例與反例，在測試分支修改 Parser，使用相同 Commit 和編譯條件重跑，對照原本命中、誤判和缺漏。匯出為獨立 GapReview.1、GapCards.1、GapFixtures.1 格式，沒有覆寫 layer1.json、cards.sqlite 或原始 Parser 覆蓋率。

### 舊版資料邊界

- 單段補卡每次送出一個缺口的語言、行號與原文（最多 50 行），及前後最多 3 行上下文（每行至多 400 字）。原文可能包含密碼、註解與 SQL 字面值，未自動遮罩。請遵循程式碼管控，確認模型服務不會再轉送到外網。請求上限 64,000 bytes，回應上限 262,144 bytes。超出時拒收。舊版 1.7 工作沒有上下文，建議重新掃描。
- 分析只針對共同未涵蓋區段，未判讀、部分未涵蓋及已在 CODE 範圍內的其他 SQL 或 ERROR 線索，請另由覆蓋率頁核對。資料表關係、動態 SQL 或錯誤語意仍需人工核實。會檢查模型引用的起訖、原文與名稱，無法保證語意正確或防止所有誤判。
- 主機預設資料目錄 ~/.codecards-layer1，設定位於 runs/gap-settings.json。API Key 只存於本機服務記憶體，重啟需重填。更改網址或 HTTP 選項即清除舊金鑰。原本共用元件探索的 CODECARDS_* 環境變數獨立使用。
- 結果位於 runs/工作ID/result.zip 和 gap-drafts.sqlite，補卡會在清理 Clone 後讀既有結果。後續草稿不包含在原掃描 ZIP，另行匯出或備份工作資料夾。請將報告、草稿、模型日誌及下載檔視為原始碼等級資料。
