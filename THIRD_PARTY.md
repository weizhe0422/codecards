# 第三方來源與聲明

本專案保留個別第三方的授權、作者資訊與變更紀錄。下列資料各自適用其原授權。

- [DelphiAST](https://github.com/RomanYankovsky/DelphiAST)（MPL 2.0）、[Tree-sitter](https://github.com/tree-sitter/tree-sitter)（MIT）和 [tree-sitter-pascal](https://github.com/Isopod/tree-sitter-pascal)（MIT）之版本、建置方式與修改在 Layer1/native/BUILD.md、patch.py 及 source/。修改後 DelphiAST 的源碼在 Layer1/native/source/DelphiAST-fpc.zip。Free Pascal 編譯器並未隨附。
- [HeidiSQL](https://github.com/HeidiSQL/HeidiSQL) 為獨立的回歸測試資料。來源版本與檔案對應參閱 Layer1/issue1557、benchmark、retrieval 下的說明及 manifest。GPL v2 文字在 Layer1/issue1557/LICENSE，壓縮檔中的原始碼保留原有標示。
- Layer1/validation/fixtures.zip 保留跨專案測試樣本與 notice/ 下的上游聲明。來源與提交見 blind.json。這些原始碼僅供靜態測試。
- 選用的 Linux 神經檢索套件見 Layer1/models/NOTICE.txt 及 APACHE-2.0.txt。Ubuntu Release 內的模型和 Python 套件依原有許可分發，包含各套件附帶的 LICENSE、ThirdPartyNotices、dist-info、licenses 或原始碼標示。Ubuntu 安裝包展開至 Layer1/models 下，Mac 不含 Linux 檢索依賴。
- 流程圖由 CodeCards 自有檢視器呈現，JSON 交換格式參考 [Archify](https://github.com/tt-a1i/archify) Workflow Schema v2。未內嵌 Archify 執行器。
