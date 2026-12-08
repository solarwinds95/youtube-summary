"""章節標題語言與自動編號 fallback（使用者 2026-12-08 裁定 A）。

_split_chapters_ 用來源語言產生自動編號標題，其餘語言由翻譯階段補上。
這些測試只驗標題文字，不碰 LLM 與網路。
"""

from __future__ import annotations

from youtube_summary.chapters import (
    _chapter_label,
    _convert_official,
    split_chapters,
)


def _seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text}


def _chap(start_time: float, title: str) -> dict:
    return {"start_time": start_time, "title": title}


# ── _chapter_label ──────────────────────────────────────────────


def test_chapter_label_zh():
    """守 _CHAPTER_WORD 的 zh 對應：不得被誤改成 "Chapter {n}" 或刪除。"""
    assert _chapter_label(1, "zh") == "第 1 章"
    assert _chapter_label(3, "zh") == "第 3 章"


def test_chapter_label_ja():
    """守 _CHAPTER_WORD 的 ja 對應。"""
    assert _chapter_label(1, "ja") == "第 1 章"


def test_chapter_label_ko():
    """守 _CHAPTER_WORD 的 ko 對應："{n}jang"，不得退回中文。"""
    assert _chapter_label(1, "ko") == "1장"
    assert _chapter_label(2, "ko") == "2장"


def test_chapter_label_en():
    """守 _CHAPTER_WORD 的 en 對應："Chapter {n}"。"""
    assert _chapter_label(1, "en") == "Chapter 1"
    assert _chapter_label(4, "en") == "Chapter 4"


def test_chapter_label_unknown_falls_back():
    """守未知語言 / None / "other" 退回預設 "Chapter {n}"，不得空標題。"""
    assert _chapter_label(1, None) == "Chapter 1"
    assert _chapter_label(2, "de") == "Chapter 2"
    assert _chapter_label(3, "other") == "Chapter 3"


# ── _convert_official / split_chapters fallback ─────────────────

_TRANSCRIPT = [
    _seg(0.0, 10.0, "a"),
    _seg(25.0, 35.0, "b"),
    _seg(45.0, 60.0, "c"),
]


def test_official_empty_title_gets_label():
    """守 _convert_official 對空標題章節套用 _chapter_label(lang)。

    突變：移除 `or _chapter_label(len(chapters) + 1, lang)` → 本測試會失敗。
    """
    meta = {"chapters": [_chap(0, ""), _chap(25, "真正標題")]}
    result = _convert_official(meta["chapters"], _TRANSCRIPT, lang="zh")
    assert len(result) == 2
    assert result[0]["title"] == "第 1 章", f"empty title 未換 label: {result[0]['title']!r}"
    assert result[1]["title"] == "真正標題"


def test_official_keeps_real_title():
    """守非空標題不被自動編號覆寫。

    突變：把 title 改成無條件 _chapter_label → 本測試會失敗。
    """
    meta = {"chapters": [_chap(0, "開場白")]}
    result = _convert_official(meta["chapters"], _TRANSCRIPT, lang="zh")
    assert len(result) == 1
    assert result[0]["title"] == "開場白"


def test_split_chapters_passes_lang():
    """守 split_chapters 將 lang 傳進 _convert_official（official 路徑）。

    需 >= 2 章才會提前回傳 official 結果，否則會落入 LLM topic split。
    突變：split_chapters 不把 lang 傳給 _convert_official → 本測試會失敗。
    """
    meta = {"chapters": [_chap(0, ""), _chap(25, "")]}
    result = split_chapters(meta, _TRANSCRIPT, lang="ko")
    assert len(result) == 2
    assert result[0]["title"] == "1장", f"lang 未傳進 _convert_official: {result[0]['title']!r}"
    assert result[1]["title"] == "2장"


def test_topic_fallback_uses_lang():
    """LLM 切章失敗時，fallback 標題必須跟隨來源語言。

    守的突變：`_chapter_label(i + 1, lang)` 退回寫死的 `f"第 {i + 1} 章"`
    → 本測試在 lang="en" 時會拿到「第 1 章」而不是 "Chapter 1"。

    `_even_split` 是 LLM 完全失敗時的保底路徑，不依賴任何 LLM 呼叫。
    """
    from youtube_summary.chapters import _even_split

    result = _even_split(_TRANSCRIPT, 3, lang="en")
    assert result[0]["title"] == "Chapter 1", \
        f"topic fallback 未跟隨 lang，實際 {result[0]['title']!r}"
    assert result[-1]["title"] == "Chapter 3"


def test_short_video_uses_lang_label():
    """短影音（<3 段）且 video title 為空時，用語言相符的編號標題。

    守的突變：`meta.get("title", "") or _chapter_label(1, lang)`
    退回 `meta.get("title", "")` → 本測試會拿到空字串。
    """
    short = [{"start": 0.0, "end": 1.0, "text": "只有一句"}]
    meta = {"title": ""}
    result = split_chapters(meta, short, lang="ja")
    assert result[0]["title"] == "第 1 章", \
        f"短影音 fallback 未生效，實際 {result[0]['title']!r}"


def test_official_whitespace_title_gets_label():
    """官方章節 title 是純空白（"" 或 "  "）時也要補編號。

    守的突變：`str(chap.get("title") or "").strip() or _chapter_label(...)`
    退回 `chap.get("title", "") or _chapter_label(...)`
    → 純空白是 truthy，`or` 不會往下走，本測試會拿到 "   "。
    """
    from youtube_summary.chapters import _convert_official

    tr = [{"start": 0.0, "end": 25.0, "text": "a"},
          {"start": 25.0, "end": 40.0, "text": "b"}]
    out = _convert_official(
        [{"title": "   ", "start_time": 0.0, "end_time": 25.0},
         {"title": "　", "start_time": 25.0, "end_time": 40.0}],
        tr, "en")
    assert out[0]["title"] == "Chapter 1", f"實際 {out[0]['title']!r}"
    assert out[1]["title"] == "Chapter 2", f"實際 {out[1]['title']!r}"


def test_llm_whitespace_title_rejected():
    """LLM 產出純空白 title 要視為格式錯誤，讓上層退回 _even_split。

    守的突變：`_parse_llm_chapters` 的檢查拿掉 `not title.strip()`
    → 本測試會拿到一個 title 為空白的 chapter，而不是 None。
    """
    from youtube_summary.chapters import _parse_llm_chapters

    tr = [{"start": 0.0, "end": 10.0, "text": "a"},
          {"start": 10.0, "end": 20.0, "text": "b"}]
    # 格式是 JSON array，不是 {"chapters": [...]}。第一版測試用錯格式，
    # 永遠回 None，突變怎麼改都不會紅——被 mutation_gate 抓到。
    raw = '[{"title":"","start_index":0},{"title":"Normal","start_index":1}]'
    assert _parse_llm_chapters(raw, tr, {}) is None, \
        "空 title 應回 None，讓上層退回 _even_split"
    raw2 = '[{"title":"已有標題","start_index":0},{"title":"  ","start_index":1}]'
    assert _parse_llm_chapters(raw2, tr, {}) is None, \
        "純空白 title 也應回 None"
