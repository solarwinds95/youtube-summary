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
        "overall": {"zh-TW": "總結。"},
        "chapters": [
            {"index": 0, "title": {"zh-TW": "第一章"}, "body": {"zh-TW": "摘要。"},
             "start": 0.0, "end": 10.0,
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

    from _html_structure import body_top_level_tags

    tags = body_top_level_tags(html)
    # 2026-12-05 起順序是 nav → main：桌面上靠 order 排成「目錄在左」，
    # 窄螢幕沒有 flex，DOM 順序就是視覺順序，nav 必須在前才不會被擋到
    # 整份逐字稿之後。
    assert tags == ["nav", "main"], f"body 的直接子元素應為 nav + main，實際 {tags}"


def test_channel_and_overall_inside_main(tmp_path):
    """頻道與總結要包在 <main> 裡，不是 body 的直屬子元素。

    2026-12-05 Haiku 盲審指出：原本用 `re.search(r"<main>(.*?)</main>")`
    掃整份文件，第一個 <main> 落在 <style> 的 CSS 註解裡，匹配從 CSS 開始，
    於是「頻道被移到 main 外」的突變仍然 PASS（假綠）。
    改成先切出 <body> 之後的內容再比對。
    """
    html = _render(tmp_path)
    body_at = html.find("<body>")
    assert body_at > 0, "找不到 body"

    main = re.search(r"<main>(.*?)</main>", html[body_at:], re.S)
    assert main, "找不到 <main>"
    assert "頻道名" in main.group(1), "頻道名不在 <main> 內"
    assert "總結。" in main.group(1), "總結不在 <main> 內"


def test_article_inside_main(tmp_path):
    """內文 <article> 要包在 <main> 裡（否則 body 會有三個子元素）。"""
    html = _render(tmp_path)
    body = re.search(r"<body>(.*)</body>", html, re.S).group(1)
    # <article> 出現在 </main> 之前
    assert body.index("<article>") < body.index("</main>"), "article 不在 main 內"


def test_nav_is_sibling_before_main(tmp_path):
    """目錄 <nav> 是 <main> 的兄弟，且在 DOM 中排在 main 之前。

    2026-12-05 改順序：桌面上靠 order 排列（nav order:1、main order:2）
    不受影響，但窄螢幕沒有 flex，DOM 順序＝視覺順序。nav 在後的話，
    手機要捲過整份逐字稿（實測 25,000px）才看得到目錄。

    守的突變：把 nav 移回 </main> 之後 → 這條紅。
    """
    html = _render(tmp_path)
    body = re.search(r"<body>(.*)</body>", html, re.S).group(1)
    nav_at = body.index("<nav")
    main_at = body.index("<main>")
    assert nav_at < main_at, "nav 必須排在 main 之前（窄螢幕目錄要置頂）"
    assert body.index("</main>") > main_at, "main 必須正常閉合"
