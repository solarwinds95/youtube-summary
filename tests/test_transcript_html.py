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
        "title": f"第 {idx} 章",
        "start": float((idx - 1) * 60),
        "end": float(idx * 60),
        "text": "純文字逐字稿",
        "text_timed": "[00:00:00] 純文字逐字稿\n[00:01:00] 第二句",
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
