# v6.1 的五個公開專案

[清單與固定提交](../../examples/sql-corpus.json) · [量測程式](../../tools/sql_corpus.py) · [驗收方法與限制](../../SQL61-VALIDATION.md)

每個樣本按檔案摘要比對，三版的輸入完全相同。共 865 份入選檔案，6 份無法解碼。未登錄任何額外元件，未人工標記真實執行結果。原始 76 個 Delphi 專案的完整清單無法取得。這一組固定樣本供後續重跑。

| 專案 | 入選 / 無法解碼 | 6.0 QUERY | 6.1 QUERY | 6.1 已解析 / 候選 / 未解析 | 6.0 → 6.1 不重複資料關聯 |
|---|---:|---:|---:|---:|---:|
| HeidiSQL | 302 / 4 | 0 | 1,919 | 0 / 132 / 1,787 | 0 → 106 |
| Logger | 29 / 0 | 25 | 57 | 42 / 3 / 12 | 14 → 45 |
| alexandria-plsql-utils | 160 / 2 | 76 | 55 | 24 / 2 / 29 | 21 → 26 |
| utPLSQL | 285 / 0 | 1,354 | 1,399 | 103 / 32 / 1,264 | 108 → 131 |
| db-sample-schemas | 89 / 0 | 19 | 47 | 38 / 1 / 8 | 16 → 85 |
| 合計 | 865 / 6 | 1,474 | 3,477 | 207 / 170 / 3,100 | 159 → 393 |

6.1 在 1,749 個檔案行位置列出 3,477 個 QUERY，其中 3,100 個未解析，集中在 HeidiSQL 和 utPLSQL。查詢分支與資料關聯分開計數，一個 QUERY 可能連到多張表，也可能沒有可用的表名。變多的節點與關聯無法用來計算找表正確率。6.1 與 9012601 在此樣本的查詢狀態、位置、關聯、缺口總數相同，六個特定修正由合成反例驗收。總數相同不保證每一筆相同。

## 環境與重跑

- [v6.0.0](v60.json) 與 [PR 原始提交](9012601.json) 取自[對照執行](https://github.com/weizhe0422/codecards/actions/runs/53120753671)。Linux x86-64、Ubuntu 24.04、Python 3.12.3、Xeon 6975P-C，記憶體 16,078,384 KiB。
- [v6.1.0](v61.json) 取自[最終引擎執行](https://github.com/weizhe0422/codecards/actions/runs/53120930364)。Linux x86-64、Ubuntu 24.04、Python 3.12.3、EPYC 7763，記憶體 16,367,500 KiB。以 Layer1 頂層非測試 Python 檔案摘要確認引擎。兩部主機硬體不同，執行時間僅供容量規劃。
- 另附 [765 組逐案差異](fixed.csv)、[12 案與相容性](paths.json)及[隨機案例分母](random.json)。生成及排除規則見驗收方法。

線上準備鏡像時，先確認固定清單內的五個 GitHub 來源。以下從原始碼根目錄執行，要求 Git 及 jq。已備妥鏡像時可直接在封閉環境執行最後一行。

```sh
jq -r '.[] | [.repo,.sha] | @tsv' examples/sql-corpus.json | while read -r name ref; do
  git init --bare -q "../mirrors/$name"
  git -C "../mirrors/$name" fetch --depth=1 --no-tags "https://github.com/$name.git" "$ref"
done
python3 -IB tools/sql_corpus.py examples/sql-corpus.json ../mirrors --engine . > public.json
```
