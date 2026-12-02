"""HTML 版面契約：Chrome 與 Preview 都必須排成「目錄 | 內文」兩欄。

守的突變：
  - body 的直接子元素超過兩個（多了 <p>）→ flex 會把它們拉進兩欄版面，
    這是 Chrome 上版面歪掉的真因。test_body_has_exactly_two_children 紅。
  - 目錄不在 body 直屬 → 桌面斷點的 nav 規則失效。
"""
import re

from youtube_summary.render_html import render_html


def _render(tmp_path):
    meta = {"id": "v1", "title": "T", "duration": 10.0, "lang": "zh-Hant",
            "channel": "頻道名"}
    summary = {
        "overall": "總結。",
        "chapters": [
            {"index": 0, "title": "第一章", "start": 0.0, "end": 10.0,
             "zh": "摘要。", "en": None},
        ],
    }
    return render_html(summary, meta, outdir=tmp_path).read_text(encoding="utf-8")


def test_body_has_exactly_two_children(tmp_path):
    """body 只能有兩個直接子元素：<main> 與 <nav>。

    桌面斷點用 body{display:flex} 排兩欄；任何額外的直接子元素都會變成
    第三個 flex 項目，被擠進欄位配置裡。Chrome 上實測到的「目錄與內文
    各自漂浮、寬度錯亂」就是這樣來的。
    """
    html = _render(tmp_path)
    body = re.search(r"<body>(.*)</body>", html, re.S).group(1)

    # 移除巢狀內容，只留第一層標籤：反覆刪掉「最內層成對標籤」直到沒有為止。
    def _top_level(markup: str) -> list[str]:
        """走一遍標籤，記錄深度 0 的開始標籤。

        用深度計數而不是正則剝殼：巢狀結構有多層，剝殼需要反覆迭代而且
        容易把「只剩一層」誤判成空。這裡要的是 body 的直接子元素，深度 0 就是答案。
        """
        depth = 0
        out: list[str] = []
        for kind, name in re.findall(r"<(/?)([a-z0-9]+)\b[^<>]*?>", markup):
            if kind == "/":
                depth -= 1
                if depth < 0:
                    depth = 0
            else:
                if depth == 0:
                    out.append(name)
                depth += 1
        return out

    tags = _top_level(body)
    assert tags == ["main", "nav"], f"body 的直接子元素應為 main + nav，實際 {tags}"


def test_channel_and_overall_inside_main(tmp_path):
    """頻道與總結要包在 <main> 裡，不是 body 的直屬子元素。"""
    html = _render(tmp_path)
    main = re.search(r"<main>(.*?)</main>", html, re.S)
    assert main, "找不到 <main>"
    assert "頻道名" in main.group(1), "頻道名不在 <main> 內"
    assert "總結。" in main.group(1), "總結不在 <main> 內"


def test_article_inside_main(tmp_path):
    """內文 <article> 要包在 <main> 裡（否則 body 會有三個子元素）。"""
    html = _render(tmp_path)
    body = re.search(r"<body>(.*)</body>", html, re.S).group(1)
    # <article> 出現在 </main> 之前
    assert body.index("<article>") < body.index("</main>"), "article 不在 main 內"


def test_nav_is_sibling_of_main(tmp_path):
    """目錄 <nav> 是 <main> 的兄弟，不是包在裡面。"""
    html = _render(tmp_path)
    body = re.search(r"<body>(.*)</body>", html, re.S).group(1)
    assert body.index("</main>") < body.index("<nav"), "nav 不在 main 之後"
