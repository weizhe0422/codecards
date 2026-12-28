# CodeCards 示範專案

此專案提供靜態建卡範本，無需執行程式、安裝 Delphi 或連上資料庫。包含一個 DFM、Delphi 表單及 PL/SQL 的預約程序。

請用 CodeCards 4.0.1 輸入本機 Git 儲存庫完整路徑，分支 main。點選卡片關聯後搜尋 E042，核對 PKG_BOOK.RESERVE 的 p_qty > v_available 條件、BOOK_INVENTORY 的數量變動及 RESERVATION 的新增動作。主卡片預期為 3 張程式卡、2 張資料卡、1 張錯誤卡和 6 條關聯。

範例中的 DbBridge 與資料庫結構是外部相依，不隨範例提供。本專案不供編譯部署。
