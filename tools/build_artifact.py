#!/usr/bin/env python3
"""把 docs/*.md 轉成可發佈為 Artifact 的「自成一體」單頁，輸出到 _artifact/。

和 build_site.py 的差別：build_site.py 輸出多個檔案，圖用相對路徑引用；
面板與 Artifact 不一定會載入相對路徑的圖，所以這裡把樣式與圖都內嵌進每一頁。
轉換邏輯（Markdown -> HTML、目錄、深淺色、中文粗體修正）沿用 build_site.py。

用法：
    python3 -m venv .venv && .venv/bin/pip install -r tools/requirements.txt
    .venv/bin/python tools/build_artifact.py                       # 輸出到 _artifact/
    .venv/bin/python tools/build_artifact.py --out /tmp/artifact
    .venv/bin/python tools/build_artifact.py --urls ~/network-artifact-urls.json

輸出：_artifact/<篇名>/index.html（每篇一個）與 _artifact/index/index.html（首頁索引）。
本腳本只負責轉換，不負責發佈；把每個 index.html 發佈成 Artifact 的步驟見 tools/README.md。

--urls 是一個 JSON 檔，把篇名對應到 Artifact 網址，例如：
    {"index": "https://…", "Nginx-Arch": "https://…", "Network-Security-Checklist": "https://…"}
有給的話，筆記之間的連結與首頁卡片會指向 Artifact；沒給的話指向 GitHub 上 main 的網址。
這個檔案放在專案之外（那是你私人 Artifact 的網址），不要提交進 repo。
"""
import argparse
import base64
import contextlib
import html
import io
import json
import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_site as bs  # noqa: E402

IMG_TYPES = {"svg": "image/svg+xml", "png": "image/png"}
MAX_BYTES = 16 * 1024 * 1024  # Artifact 單頁上限 16 MiB
README_ROW = re.compile(r"^\|\s*\[[^\]]+\]\(docs/([A-Za-z0-9._-]+)\.md\)\s*\|\s*(.+?)\s*\|\s*$", re.M)


def readme_descriptions() -> dict:
    """首頁卡片與搜尋說明的文字，取自 README 的分類表（一篇一列）。"""
    text = (bs.REPO / "README.md").read_text(encoding="utf-8")
    return {m.group(1): m.group(2) for m in README_ROW.finditer(text)}


class ArtifactSite(bs.Site):
    """沿用 build_site.Site，只把每篇的說明改成 README 分類表裡的文字。"""

    def __init__(self, out):
        super().__init__(out)
        descs = readme_descriptions()
        self.cats = [("筆記", [(s, descs.get(s, d)) for _, items in self.cats for s, d in items])]
        self.cat_of = {s: "筆記" for s in self.order}
        self.desc = {s: d for _, items in self.cats for s, d in items}


def search_meta(title: str, desc: str, sections: int, figures: int) -> str:
    """Artifact 要求的 <meta name="claude:search">：2 到 4 句、少於 600 字，只寫頁面看得到的內容。"""
    parts = [f"「{title}」的筆記頁面。", f"{desc[:300]}。" if desc else ""]
    parts.append(f"共 {sections} 個章節" + (f"、{figures} 張示意圖" if figures else "") + "，附章節目錄。")
    parts.append("繁體中文，淺色與深色模式皆可閱讀。")
    text = "".join(p for p in parts if p)
    return f'<meta name="claude:search" content="{html.escape(text[:590], quote=True)}">'


def make_page(raw: str, tmp: pathlib.Path, url_for, sections: int, title: str, desc: str, is_index: bool) -> str:
    # 樣式內嵌
    css = (tmp / "style.css").read_text(encoding="utf-8")
    raw = raw.replace('<link rel="stylesheet" href="style.css">', f"<style>\n{css}</style>")
    # 圖（SVG、PNG）內嵌成 data URI（SVG 內的深淺色樣式仍然有效）
    figures = 0

    def inline_img(m):
        nonlocal figures
        data = base64.b64encode((tmp / m.group(1)).read_bytes()).decode()
        figures += 1
        return f'src="data:{IMG_TYPES[m.group(2)]};base64,{data}"'

    raw = re.sub(r'src="(figures/[^"]+\.(svg|png))"', inline_img, raw)
    # 直接連到圖檔的連結（例如「開啟完整流程圖」）改指向 GitHub，單頁裡沒有那個檔案
    raw = re.sub(r'href="(figures/[^"]+)"', lambda m: f'href="{bs.GITHUB_DOCS}{m.group(1)}"', raw)
    # 轉換時關閉了原始 HTML，只還原可展開區塊 <details><summary>，其他標籤仍當成文字
    raw = re.sub(r"<p>&lt;details&gt;\s*&lt;summary&gt;(.*?)&lt;/summary&gt;</p>", r"<details><summary>\1</summary>", raw)
    raw = raw.replace("<p>&lt;/details&gt;</p>", "</details>")
    # Markdown 的勾選框 - [ ] 在這裡只是文字，轉成符號比較清楚
    raw = re.sub(r"<li>\[ \] ", "<li>☐ ", raw)
    raw = re.sub(r"<li>\[[xX]\] ", "<li>☑ ", raw)
    # 站內連結（X.html、index.html）改成 Artifact 或 GitHub 網址
    raw = re.sub(r'href="([A-Za-z0-9._-]+)\.html(#[^"]*)?"', lambda m: f'href="{url_for(m.group(1))}{m.group(2) or ""}"', raw)
    if is_index:  # build_site 的首頁是片段，沒有 doctype 與 head/body；Artifact 要求完整的 HTML 文件
        head, _, rest = raw.partition('<div class="hub">')
        raw = (
            '<!doctype html>\n<html lang="zh-Hant">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'{head}</head>\n<body>\n<div class="hub">{rest}</body>\n</html>\n'
        )
    meta = search_meta(title, desc, sections, figures)
    raw, n = re.subn(r"(</title>)", lambda m: m.group(1) + "\n" + meta, raw, count=1)
    assert n == 1, "找不到 <title>"
    return raw


def check(name: str, page: str):
    """產出前的自我檢查：有問題就停下來，不要把壞頁面交出去。"""
    problems = []
    if not page.lstrip().lower().startswith("<!doctype html>"):
        problems.append("不是以 <!doctype html> 開頭")
    if re.search(r'src="figures/', page):
        problems.append("還有沒內嵌的相對路徑圖")
    if re.search(r'href="[^"#:]+\.html', page):
        problems.append("還有指向 .html 的站內連結")
    if "claude:search" not in page:
        problems.append("缺少 claude:search")
    if page.count("data:image") > 200:
        problems.append("內嵌圖超過 200 張，Artifact 審查可能無法通過")
    if len(page.encode("utf-8")) > MAX_BYTES:
        problems.append("超過 16 MiB")
    if "**" in re.sub(r"<pre.*?</pre>|<code.*?</code>", "", page, flags=re.S):
        problems.append("殘留的 ** （粗體沒轉成功）")
    if problems:
        raise SystemExit(f"{name}：" + "；".join(problems))


def main():
    ap = argparse.ArgumentParser(description="docs/*.md -> 可發佈為 Artifact 的自成一體單頁")
    ap.add_argument("--out", default=str(bs.REPO / "_artifact"), help="輸出目錄（預設 _artifact/）")
    ap.add_argument("--urls", help="JSON 檔：篇名（與 index）對應的 Artifact 網址")
    args = ap.parse_args()
    out = pathlib.Path(args.out)

    urls = {}
    if args.urls:
        urls = json.loads(pathlib.Path(args.urls).read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        site = ArtifactSite(tmp)
        with contextlib.redirect_stdout(io.StringIO()):  # 沿用 build_site 的轉換，不要它的進度輸出
            site.build()
        unknown = set(urls) - set(site.order) - {"index"}
        if unknown:
            raise SystemExit("--urls 有不認得的篇名：" + "、".join(sorted(unknown)))

        def url_for(name: str) -> str:
            if name in urls:
                return urls[name]
            return bs.GITHUB if name == "index" else bs.GITHUB_DOCS + name + ".md"

        pages = {}
        for slug in site.order:
            title, sections, _ = site.stats[slug]
            raw = (tmp / f"{slug}.html").read_text(encoding="utf-8")
            pages[slug] = make_page(raw, tmp, url_for, sections, title, site.desc[slug], False)
        pages["index"] = make_page(
            (tmp / "index.html").read_text(encoding="utf-8"), tmp, url_for,
            len(site.order), bs.SITE_TITLE, f"網路相關的中文筆記集，共 {len(site.order)} 篇", True,
        )

    for name, page in pages.items():
        check(name, page)
        d = out / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(page, encoding="utf-8")
        print(f"{name:28s} {len(page.encode('utf-8')) // 1024:5d} KB  圖 {page.count('data:image'):2d}  -> {d / 'index.html'}")
    print("OK ->", out)


if __name__ == "__main__":
    main()
