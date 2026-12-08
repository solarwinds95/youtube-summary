"""逐字稿區段（HTML）。使用者定案：文件最後獨立一段，預設輸出。

守的突變：
  M1  沒有 id="transcript" → test_html_has_transcript_section 紅
  M2  章節數不符 → test_transcript_has_all_chapters 紅
  M3  缺 text_timed 時拋錯 → test_handles_missing_text_timed 紅
  M4  時間戳沒拆行 → test_glued_timestamps_are_split 紅
  M5  逐字稿出現在章節之前 → test_transcript_after_chapters 紅
"""

from youtube_summary.render_html import render_html


def _meta(**overrides):
    base = {
        "id": "vid123",
        "title": "你好，YouTube：測試 / 標題",
        "url": "https://youtube.com/watch?v=vid123",
        "channel": "測試頻道",
        "duration": 3700.0,
        "lang": "zh",
    }
    base.update(overrides)
    return base


def _chapter(idx, **overrides):
    ch = {
        "index": idx - 1,
        "start": float((idx - 1) * 60),
        "end": float(idx * 60),
        "text": "純文字逐字稿",
        "text_timed": "[00:00:00] 純文字逐字稿\n[00:01:00] 第二句",
        "title": {"zh-TW": f"第 {idx} 章"},
        "body": {"zh-TW": f"第 {idx} 章的中文摘要。"},
        "zh": f"第 {idx} 章的中文摘要。",
        "en": None,
        "lang": "zh",
    }
    ch.update(overrides)
    return ch


def _summary(chapters, provenance="manual", overall="這是整體一句話總結。"):
    return {"chapters": chapters, "provenance": provenance, "overall": overall}


def _render(tmp_path, summary, meta):
    out = render_html(summary, meta, outdir=tmp_path)
    return out.read_text(encoding="utf-8")


def test_html_has_transcript_section(tmp_path):
    """M1：_render_transcript 回空字串或不存在，這裡必須紅。"""
    content = _render(
        tmp_path,
        _summary([_chapter(1), _chapter(2)]),
        _meta(),
    )
    assert 'id="transcript"' in content


def test_transcript_has_all_chapters(tmp_path):
    """M2：章節數不符（漏章、多章）必須紅。"""
    content = _render(
        tmp_path,
        _summary([_chapter(1), _chapter(2), _chapter(3)]),
        _meta(),
    )
    for i in (1, 2, 3):
        assert f'{i:02d}. 第 {i} 章' in content, f"章節 {i} 缺在逐字稿區段"


def test_handles_missing_text_timed(tmp_path):
    """M3：沒有 text_timed 時若拋錯就紅；這裡要優雅降級用 text。"""
    content = _render(
        tmp_path,
        _summary([_chapter(1, text_timed=None)]),
        _meta(),
    )
    assert 'id="transcript"' in content
    assert "純文字逐字稿" in content


def test_glued_timestamps_are_split(tmp_path):
    """M4：黏在一起的 text_timed 必須在輸出時拆行。

    守的突變：移除 re.sub → 這條紅。
    """
    glued = "[00:00:05] 第一句[00:00:12] 第二句[00:00:14] 第三句"
    content = _render(
        tmp_path,
        _summary([_chapter(1, text_timed=glued)]),
        _meta(),
    )
    # 每一句都在自己的行上（第一個時間戳緊接 <pre>，不再前面加換行）
    assert "[00:00:05] 第一句\n[00:00:12] 第二句" in content
    assert "[00:00:12] 第二句\n[00:00:14] 第三句" in content
    # 不會出現兩個時間戳黏在同一行
    assert "第一句[00:00:12]" not in content


def test_transcript_after_chapters(tmp_path):
    """M5：逐字稿區段要在所有章節摘要之後。"""
    content = _render(
        tmp_path,
        _summary([_chapter(1), _chapter(2)]),
        _meta(),
    )
    transcript_idx = content.index('id="transcript"')
    tail = content[transcript_idx:]
    # 章節標題不應再出現在逐字稿區段內
    assert "### 第 1 章" not in tail
    assert "### 第 2 章" not in tail
    # 逐字稿在 </body> 之前
    body_idx = content.index("</body>")
    assert transcript_idx < body_idx


from _html_structure import body_top_level_tags as _body_top_level_tags


def test_body_has_exactly_two_element_children():
    """body 必須恰好有兩個直接子元素：<nav> 和 <main>。

    2026-12-05 實測：逐字稿 <section> 原本放在 </main> 之後，成了第三個
    flex item。桌面斷點 body{display:flex} 下，<main> 被壓成 width=0，
    逐字稿區反而佔滿左側，摘要欄位只剩一個字寬。

    順序是 nav → main（窄螢幕目錄要置頂，見 test_nav_is_sibling_before_main）。

    守的突變：把逐字稿移出 main → 這條紅。
    """
    import tempfile

    from youtube_summary.render_html import render_html

    summary = _summary([_chapter(1)])
    meta = _meta()

    html = (render_html(summary, meta, outdir=tempfile.mkdtemp())).read_text(encoding="utf-8")

    tags = _body_top_level_tags(html)
    assert tags == ["nav", "main"], (
        f"body 應只有 nav + main 兩個直接子元素，實際 {tags}"
    )
    # 逐字稿必須真的被渲染（不是因為沒渲染才剛好只有兩個子元素）
    assert 'id="transcript"' in html, "逐字稿區沒有渲染，這條測試失去意義"


def test_transcript_section_is_inside_main():
    """逐字稿區必須在 <main> 裡面，不能是 body 的直接子元素。"""
    import tempfile

    from youtube_summary.render_html import render_html

    summary = _summary([_chapter(1)])
    meta = _meta()

    html = (render_html(summary, meta, outdir=tempfile.mkdtemp())).read_text(encoding="utf-8")

    # 從 <body> 之後開始搜尋：<style> 的註解裡也有 "<main>" 字樣
    # （描述版面規則時寫的），直接 find("<main>") 會撞到它。
    body_at = html.find("<body>")
    assert body_at > 0, "找不到 body"

    main_start = html.find("<main>", body_at)
    main_end = html.find("</main>", body_at)
    transcript_start = html.find('<section id="transcript"', body_at)

    assert main_start > 0 and main_end > 0 and transcript_start > 0, "缺少必要結構"
    assert main_start < transcript_start < main_end, (
        "逐字稿 section 必須在 main 之內"
    )


def test_body_top_level_parser_handles_void_and_script():
    """結構解析器不能把 void 元素或 script 內容當成容器。

    Haiku 盲審指出：用正則數 depth 時，`<br>`、`<hr>`、`<img>`（無斜線）
    或 script 內含 `a<b` 都會讓正確結構被判紅。

    守的突變：改回正則數 depth → 這條紅。
    """
    cases = [
        ("<body><nav></nav><main></main></body>", ["nav", "main"]),
        ("<body><nav></nav><main><br><img src=x><hr></main></body>", ["nav", "main"]),
        ("<body><nav></nav><main><script>var a = 1 < 2;</script></main></body>",
         ["nav", "main"]),
        ("<body><nav></nav><main><br/></main></body>", ["nav", "main"]),
        ("<body><nav></nav><main></main><section id=t></section></body>",
         ["nav", "main", "section"]),
        # 2026-12-05 Haiku 盲審補的案例：void 元素「之後」還有頂層元素。
        # 前一組的 void 全在 main 內部，正則版的深度漂移會被內層吸收，
        # 所以突變 SURVIVED。這兩個把 void 放在頂層之間，漂移就會外顯。
        ("<body><main><br></main><section id=t></section></body>",
         ["main", "section"]),
        # 頂層 <br> 在 DOM 裡**確實是** body 的直接子元素，計入 top。
        # 不計入會讓「插 <br> 在 nav 與 main 之間」的突變 SURVIVED
        # （Chrome 實測 1440px 下 main 被推開 40px）。
        ("<body><nav></nav><br><main></main></body>", ["nav", "br", "main"]),
        # 非 void 的自閉合寫法：瀏覽器仍視為元素
        ('<body><nav></nav><main></main><section id="t"/></body>',
         ["nav", "main", "section"]),
        # script 內含會干擾正則的比較運算
        ('<body><nav></nav><main><script>if (a<b && c>d) {}</script></main></body>',
         ["nav", "main"]),
    ]
    for html, expect in cases:
        got = _body_top_level_tags(html)
        assert got == expect, f"{html[:50]} → 期望 {expect}，實際 {got}"


def test_chapter_summary_is_escaped():
    """章節摘要裡的 HTML 標籤必須被轉義，不能原樣輸出。

    Haiku 盲審指出 _build_chapter_section 的 `<p>{zh}</p>` 沒有轉義。
    LLM 若吐出 `<br>` 或 `<b`，會改動輸出結構（也會讓結構測試誤判）。

    守的突變：把 _escape_html(zh) 改回 zh → 這條紅。
    """
    import tempfile

    from youtube_summary.render_html import render_html

    ch = _chapter(1, body={"zh-TW": "前段<br>中段<b>粗體</b>後段"})
    summary = _summary([ch])
    meta = _meta()

    html = (render_html(summary, meta, outdir=tempfile.mkdtemp())).read_text(encoding="utf-8")

    assert "<br>中段" not in html, "摘要裡的 <br> 沒有被轉義"
    assert "&lt;br&gt;" in html, "應輸出轉義後的 &lt;br&gt;"
    assert "<b>粗體</b>" not in html, "摘要裡的 <b> 沒有被轉義"


def test_tablet_nav_aligned_with_main():
    """768–1199px 時 nav 必須跟 main 一樣置中對齊。

    2026-12-05 Haiku 盲審實測：原本只有 main 有 max-width，nav 是全寬
    1136px 靠左（1199px 時 main 是 760px 置中），視覺上錯位。

    守的突變：把 CSS 的 `nav { max-width: 760px; margin: 0 auto; }` 拿掉
    → 這條紅。
    """
    import re
    import tempfile

    from youtube_summary.render_html import render_html

    summary = _summary([_chapter(1)])
    meta = _meta()

    html = (render_html(summary, meta, outdir=tempfile.mkdtemp())).read_text(encoding="utf-8")

    # 抓 768-1199 那個 media query 區塊。
    # 表頭放寬成「含 768px 與 1199px 的第一個 {」，避免 CSS 被排版成
    # 兩行時誤報（Haiku 盲審實測：原本的寫法拆行就假紅，Chrome 其實是對齊的）。
    m = re.search(
        r"@media[^{]*768px[^{]*1199px[^{]*\{(.*?)\n\}",
        html, re.S,
    )
    assert m, "找不到平板斷點的 media query"
    block = m.group(1)

    # 兩個屬性都要驗：只驗 max-width 會讓「拿掉 margin: 0 auto」的突變
    # SURVIVED（Chrome 實測 1199px：nav x=24 vs main x=219.5，錯位 195px）。
    for sel in ("main", "nav"):
        rule = re.search(rf"{sel}\s*\{{([^}}]*)\}}", block)
        assert rule, f"{sel} 不在平板斷點的規則裡"
        body = rule.group(1)
        assert re.search(r"max-width:\s*760px", body), f"{sel} 缺少 max-width: 760px"
        assert re.search(r"margin:\s*0\s+auto", body), (
            f"{sel} 缺少 margin: 0 auto，會與另一個元素錯位"
        )
