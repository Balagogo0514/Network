# tools/：把 docs/ 轉成網頁

`build_site.py` 把 `docs/*.md` 轉成共用樣式的靜態網頁：一個首頁索引加每篇一頁，含章節目錄導覽、深淺色主題與手機版面。

## 使用

```bash
python3 -m venv .venv
.venv/bin/pip install -r tools/requirements.txt
.venv/bin/python tools/build_site.py            # 輸出到 _site/
.venv/bin/python tools/build_site.py --out /tmp/site   # 指定輸出目錄
```

輸出是純靜態檔案（`index.html`、每篇的 `.html`、`style.css`），可直接用瀏覽器開 `_site/index.html`，或放到任何靜態網站主機。`_site/` 與 `.venv/` 已加入 `.gitignore`，不會被提交。

## 目錄

| 檔案 | 說明 |
|---|---|
| `build_site.py` | 轉換腳本 |
| `build_artifact.py` | 轉成可發佈為 Artifact 的自成一體單頁（見文末） |
| `requirements.txt` | 依賴（`markdown-it-py`，CommonMark 規則，與 GitHub 的巢狀清單判定一致） |
| `site/style.css` | 共用樣式，色彩全用 token，淺色／深色各一組 |

## 新增文件

把 `.md` 放進 `docs/`，重跑腳本即可。沒有列在 `build_site.py` 的 `CATS` 裡的文件，會自動放進首頁的「其他」分類，說明取自檔案開頭的第一段文字。想放進特定分類或自訂一句話說明，編輯 `CATS`。

## 轉換細節

- 標題（`#`）改由頁首顯示，內文從第一個 `##` 開始；`##`、`###` 組成目錄。
- 表格包在可橫向捲動的容器裡，手機上不會撐寬頁面。
- ` ```mermaid ` 區塊輸出為 `<pre class="mermaid">`，由支援 Mermaid 的檢視環境渲染；不支援時顯示為原始碼文字。
- 單獨一行的 `$$ … $$` 公式以 KaTeX 的 MathML 輸出渲染（載入 cdnjs 上的 KaTeX 0.16.9）；載入失敗時顯示原始 LaTeX。其他地方的 `$` 不當作公式。
- 「粗體結尾為標點、後面緊接中文字」時，CommonMark（含 GitHub）不認結尾的 `**`，會把星號原樣露出來；本腳本在轉換前處理這種情況，頁面上會顯示成正確的粗體。
- 文件之間的相對連結（`X.md`）會轉成 `X.html`。
- 圖片放在 `docs/figures/`，筆記內以 `figures/xxx.svg` 相對路徑引用；建置時整個資料夾會複製到輸出的 `figures/`。SVG 內可用 `prefers-color-scheme` 讓圖跟著深淺色切換。

## 注意事項

- **頁面是轉換版**，原始 Markdown 以 repo 為準。
- 網頁載入 Google Fonts（Noto Sans TC、JetBrains Mono）；離線時退回系統字型。

---

# build_artifact.py：轉成可發佈為 Artifact 的單頁

右側面板與 Artifact 不一定會載入 Markdown 裡相對路徑的圖（`figures/xxx.svg`），所以直接開 `.md` 常看不到圖。`build_artifact.py` 沿用 `build_site.py` 的轉換（目錄、深淺色、中文粗體修正），再把**樣式與圖都內嵌**，每篇輸出成一個自成一體的 `index.html`。

## 使用

```bash
python3 -m venv .venv
.venv/bin/pip install -r tools/requirements.txt
.venv/bin/python tools/build_artifact.py                                  # 輸出到 _artifact/
.venv/bin/python tools/build_artifact.py --out /tmp/artifact
.venv/bin/python tools/build_artifact.py --urls ~/network-artifact-urls.json
```

輸出：`_artifact/<篇名>/index.html`（每篇一個）與 `_artifact/index/index.html`（首頁索引）。`_artifact/` 已加入 `.gitignore`。

- **只負責轉換，不負責發佈。** 把每個 `index.html` 發佈成 Artifact 的方式見下面的流程。
- **`--urls`**：一個 JSON 檔，把篇名（以及 `index`）對應到 Artifact 網址，例如 `{"index": "https://…", "Nginx-Arch": "https://…"}`。有給的話，筆記之間的連結與首頁卡片會指向 Artifact；沒給的話指向 GitHub 上 `main` 的網址。這個檔案放在專案之外，**不要提交進 repo**（那是私人 Artifact 的網址）。
- 說明文字（首頁卡片與 Artifact 的 `claude:search` 描述）取自 `README.md` 分類表的對應列，所以新增筆記時要先更新 README。
- 產出前會自我檢查：以 `<!doctype html>` 開頭、沒有殘留的相對路徑圖或 `.html` 站內連結、有 `claude:search`、內嵌圖不超過 200 張、不超過 16 MiB、沒有殘留的 `**`。有問題就停下來，不會寫出壞頁面。

## 更新 Artifact 的流程

1. **先合併，再更新**：Artifact 以 `main` 上的 Markdown 為準，等 PR 合併後再轉換。
2. 在 `main` 的最新內容上執行 `build_artifact.py`（有 Artifact 網址的話加 `--urls`）。
3. 在瀏覽器開 `_artifact/<篇名>/index.html` 檢查：圖都載入、桌機與手機寬度沒有橫向捲軸、連結正確。
4. 用 Claude 的發佈工具，以**既有的 slug 與目前的版本**更新同一個 Artifact（不要新建，網址才不會變）；`base_version` 必須是正在使用的那一版。
5. 更新範圍：
   - 某篇 `docs/*.md` 改了：更新該篇，以及首頁索引（資料日期、章節數、圖數會變）。
   - `README.md` 的分類表改了：更新首頁索引。
   - 新增或刪除筆記：新增或刪除對應的 Artifact，並更新首頁索引與所有互相連結。
   - 只改 `tools/` 等和內容無關的檔案：不用更新。

## 注意事項

- 頁面是**某個時間點的轉換版**，Markdown 改了不會自動更新；內容以 repo 的 Markdown 為準。
- Artifact 預設只有建立者看得到，分享由擁有者在頁面上自行決定。
- 一次更新後，已開啟頁面的人會被重新載入；這些頁面沒有輸入欄位，不會遺失資料。
