# CodeCards Studio 2.7.2

2.7.2 新增互動流程圖、Git 片段核對與必要路徑檢查。詳見 Layer1/FLOWMAP.md。Mac 版使用 CodeCards-2.7.2-Mac.zip，Apple Silicon 可沿用通過校驗的原生解析器。以下示範 Ubuntu。
適合 Ubuntu 封閉網路的個人工作台。沿用 Synedria 的個人安裝、Console 四步設定及 Studio 操作方式。支援 Delphi 與 PL/SQL 建卡，不需安裝 Synedria 或啟動 Parser Agent。

## 初次使用

使用一般帳號。準備 Python 3.9 以上（含 sqlite3、ssl、zlib）與 Git。DelphiAST 及 Tree-sitter Pascal 隨附 Linux x86-64 版本，建議 glibc 2.34 以上，安裝目錄必須能執行二進位檔。若選用 CPU 神經檢索，另需 CPython 3.12、glibc 2.34 以上及 libseccomp.so.2。生成式模型由內部服務提供。

先停止舊版服務。預設沿用 ~/.codecards-layer1，更新前請備份。若需完全獨立的試用資料夾，請在安裝及後續每次操作前，於該終端機執行以下指令。

```sh
export CODECARDS_HOME="$HOME/.codecards-trial"
```

取得可信任的 ZIP 後，在檔案所在目錄執行下列指令。安裝不需 sudo、pip 或外部網路。manifest.json 用來檢查檔案一致性，請另外核對發行來源。

```sh
python3 -I CodeCards-2.7.2-Ubuntu.zip
~/.local/bin/codecards doctor
~/.local/bin/codecards start
```

若要先檢閱程式，可解壓縮到空資料夾後在內執行 `sh install.sh`。兩種入口使用相同安裝器。加上 `--no-setup` 跳過終端設定，在網頁完成。執行成功後可移除下載或解壓的副本。

1. **工作區**　設定名稱、預設分支及範例或 Git 來源。
2. **解析器**　用方向鍵移動、空白鍵勾選、Enter 確認、Esc 退出。文字終端可輸入逗號分隔的序號。第一套產生主卡片，其餘用於比較。PL/SQL 使用共用解析器，三套選項只切換 Delphi 前端。
3. **服務**　預設埠為 8867，0 會自動分配。建議完成後清除暫存副本。
4. **確認**　核對後儲存。網頁和終端共用設定，埠號變更在重啟後生效。取消設定不會移除已安裝的程式。

Studio 在前景執行，僅監聽 127.0.0.1。輸入終端顯示的登入碼，請勿對外分享。可在另一個終端使用相同帳號與工作區查詢登入碼。登出使此服務現有瀏覽器工作階段失效。關閉分頁不會停止服務，請等任務完成後按 Ctrl+C。每次重啟會換登入碼。

```sh
~/.local/bin/codecards token
~/.local/bin/codecards status
~/.local/bin/codecards console
~/.local/bin/codecards setup
```

編輯終端設定前請先停止服務。若需非互動初始設定，執行 `~/.local/bin/codecards setup --defaults`，已有設定時會拒絕覆寫。

## 無桌面的 Ubuntu

若網路政策允許 SSH 轉送，Ubuntu 執行第一個指令，工作站執行第二個指令，將 user 和 ubuntu-host 改成實際帳號及主機。

```sh
~/.local/bin/codecards start --no-browser --port 8867
ssh -N -L 127.0.0.1:8867:127.0.0.1:8867 user@ubuntu-host
```

工作站以瀏覽器開啟 http://127.0.0.1:8867/ 並輸入登入碼。分支路徑、Git 憑證及 CA 憑證均以 Ubuntu 主機為準。

## 第一次建卡

先選「圖書範例」，依序勾選 CodeCards、DelphiAST、Tree-sitter Pascal，預覽後確認。這組範例預期主解析器有 6 張程式卡、3 張資料卡、1 張錯誤卡、8 條關聯。按「卡片關聯」選 PKG_BOOK.RESERVE，核對 BOOK_INVENTORY、RESERVATION、E042 和程式行號。按「解析覆蓋率」切換 Delphi 及 PL/SQL 查看未涵蓋區段。行覆蓋率只說明是否落在可辨識的程式範圍內，不代表所有 SQL 和錯誤都已正確建卡。

切換「Git 儲存庫」可填主機上的絕對路徑或內部 Git HTTPS、SSH URL 和分支。勿把憑證放在 URL。先在相同帳號完成 Git 驗證。請只選擇允許存取的目的地。清除僅限此次 clone 暫存，原始 Git、結果 ZIP、來源資訊及可能含程式碼的紀錄會保留。請按資料保存規定保管工作區與結果檔。

建卡不需 LLM。從「工作區設定」開啟「設定並測試 LLM」，填入內部 OpenAI 相容的完整 Chat Completions URL、模型名稱、金鑰和選用的 CA 檔。金鑰只在該服務的記憶體內，重啟需重填。送出程式片段前請核對目的地與資料。其他功能請從「工程工具」及「進階模式」進入。

## 版本及資料

安裝版本放在 ~/.local/share/codecards/releases/2.7.2-摘要，入口為 ~/.local/bin/codecards。安裝程式不修改 PATH、登入腳本或系統服務。重裝會驗證相同版本，保留舊版資料及不同版本的程式。如要切回先前發行版，請先停止服務並使用當時的安裝包和相容的資料備份。解除安裝時可在確認路徑後移除上述命令及不用的版本目錄。請另外管理工作區資料。

完整測試可在解壓後進入 Layer1，執行 `python3 -EsB -X utf8 -m unittest -q`。進階操作請參閱 Layer1/UBUNTU.md、SEMANTIC.md、PILOT.md 及 RETRIEVAL.md。隨附的舊版實驗報告保留各自版本及實測條件。
