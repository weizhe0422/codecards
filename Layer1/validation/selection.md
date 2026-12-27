# 選樣與評分異動紀錄

搜尋以 GitHub 回傳的提交為母體，非窮舉所有工單。先凍結檢索與評分，取 fixes、fixed、closes 等字彙匹配的提交。樣本不足時向較早的日期視窗延伸。Double Commander 取 components/doublecmd 與 src/platform，mORMot2 取 src/core，SynEdit 取 Source。每個範圍納入 PAS 和 INC。跨專案題保留所有條件編譯分支，關閉共同前處理，部分程式碼可能不屬於同一目標平台。HeidiSQL 沿用原設定。

- Double Commander 取 #2666、#2651、#2631。#2664 修改翻譯檔，#2647 取不到原 issue 且為重複方法，#2639 只有新增行，均略過。#2631 取明指 root cause 的提交。三題首輪答案只有函式名，評分器要求完整名稱。確定父提交的 unit 後，按一致方式加前綴，保留原 unqualified 欄位及原代表行。修正前這三題均無法匹配答案，修正後三題都可核對，僅 #2651 前五命中。未更動排名、入選工單或評分程式。
- mORMot2 取 #369，修復包含一個 PAS 及版本資訊 mormot.commit.inc。#425 是 PR，#306 只有編譯條件指令刪除，#441 修改多份 PAS 且外部編號與 GitHub 標題不符。#369 原始碼含目標方法，但未找到符合的程式卡，保留計零。
- SynEdit 向前延伸至 2017–2021 提交。#182 改 DPK，#148、#150、#129、#118 涉及多檔，#151 僅改資源字串，#53 仍開啟。選 #100 與 #112，均取實作方法中的第一個適用修改行。題數已滿，沒有再選 Castle Game Engine。
- 各工單來源由 https://github.com/ 加上 blind.json 的 project 及 /issues/number 組成。GitHub 工單、修復前來源與修復提交可由報告點選。所有標題與答案只用於測試。評分前不傳入修復差異或標註給搜尋器。這些是開發後留出的公開範例，並非第三方主持的雙盲試驗。
