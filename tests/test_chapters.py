"""Chapter splitting unit tests — no LLM calls."""

from __future__ import annotations

import pytest



from youtube_summary.chapters import (
    split_chapters,
    _convert_official,
    _fill_gaps,
    _even_split,
    _estimate_n,
    _strip_fence,
)


# ── helpers ────────────────────────────────────────────────────────

def _seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text}


def _meta(title: str = "測試影片", chapters=None) -> dict:
    m = {"title": title, "duration": 100.0}
    if chapters is not None:
        m["chapters"] = chapters
    return m


def _chap(start_time: float, title: str) -> dict:
    return {"start_time": start_time, "title": title}


# ── fake LLM responses ────────────────────────────────────────────

def fake_llm_ok(prompt: str) -> str:
    return '```json\n[{"title": "開場", "start_index": 0}, {"title": "主題", "start_index": 5}]\n```'


def fake_llm_bad_json(prompt: str) -> str:
    return "這不是 JSON"


def fake_llm_unordered(prompt: str) -> str:
    return '```json\n[{"title": "B", "start_index": 5}, {"title": "A", "start_index": 0}]\n```'


def fake_llm_out_of_range(prompt: str) -> str:
    return '```json\n[{"title": "A", "start_index": 0}, {"title": "B", "start_index": 999}]\n```'


# ── transcripts ────────────────────────────────────────────────────

TRANSCRIPT_10 = [
    _seg(0.0, 2.0, "第一段"),
    _seg(2.0, 4.0, "第二段"),
    _seg(4.0, 6.0, "第三段"),
    _seg(6.0, 8.0, "第四段"),
    _seg(8.0, 10.0, "第五段"),
    _seg(10.0, 12.0, "第六段"),
    _seg(12.0, 14.0, "第七段"),
    _seg(14.0, 16.0, "第八段"),
    _seg(16.0, 18.0, "第九段"),
    _seg(18.0, 20.0, "第十段"),
]

TRANSCRIPT_2 = [
    _seg(0.0, 5.0, "第一段"),
    _seg(5.0, 10.0, "第二段"),
]

TRANSCRIPT_0 = []

# Transcript for TED official chapters test (start_times at 0, 88, 176, 309)
TRANSCRIPT_TED = [
    _seg(0.0, 10.0, "intro text"),
    _seg(85.0, 95.0, "break tension content here"),
    _seg(170.0, 180.0, "add more filler stuff"),
    _seg(300.0, 400.0, "change the tone ending here"),
]


# ── acceptance: empty transcript ─────────────────────────────────

def test_empty_transcript_returns_empty_list():
    """逐字稿 0 段時回傳 []，不拋錯。"""
    result = split_chapters(_meta(), TRANSCRIPT_0)
    assert result == []


# ── acceptance: short transcript ─────────────────────────────────

def test_short_transcript_single_chapter():
    """逐字稿只有 2 段時回傳 1 章，標題 == 影片標題。"""
    result = split_chapters(_meta(title="我的影片"), TRANSCRIPT_2)
    assert len(result) == 1
    assert result[0]["title"] == "我的影片"
    assert result[0]["start"] == 0.0
    assert result[0]["end"] == 10.0
    # text is raw concatenation, no cleaning
    assert result[0]["text"] == "第一段第二段"
    assert result[0]["source"] in ("official", "topic")


# ── acceptance: official chapters TED ────────────────────────────

def test_official_chapters_ted_example():
    """官方章節：TED 範例，4 章第一章 <Untitled> → 3 章，標題不含 <。"""
    meta = _meta(chapters=[
        _chap(0, "<Untitled Chapter 1>"),
        _chap(88, "break the tension"),
        _chap(176, "add more filler"),
        _chap(309, "change the tone"),
    ])
    result = split_chapters(meta, TRANSCRIPT_TED)

    # After filtering <Untitled>, 3 chapters remain
    assert len(result) == 3, f"expected 3 chapters, got {len(result)}: {[c['title'] for c in result]}"

    # No title contains < or >
    for ch in result:
        assert "<" not in ch["title"], f"title has <: {ch['title']!r}"
        assert ">" not in ch["title"], f"title has >: {ch['title']!r}"

    # First chapter starts at 0 (merged from filtered first)
    assert result[0]["start"] == 0.0, f"first start={result[0]['start']}"

    # Time continuity: end of n == start of n+1
    for i in range(len(result) - 1):
        assert result[i]["end"] == result[i + 1]["start"], (
            f"gap between ch {i} end={result[i]['end']} and ch {i+1} start={result[i+1]['start']}"
        )

    # Last chapter end = transcript[-1]["end"]
    assert result[-1]["end"] == 400.0, f"last end={result[-1]['end']}"

    # Source is official
    for ch in result:
        assert ch["source"] == "official", f"source={ch['source']}"


# ── acceptance: time continuity ──────────────────────────────────

def test_chapter_time_continuity():
    """章節時間連續：第 n 章的 end == 第 n+1 章的 start。"""
    meta = _meta(chapters=[
        _chap(0, "第一章"),
        _chap(50, "第二章"),
        _chap(100, "第三章"),
    ])
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(45.0, 55.0, "b"),
        _seg(95.0, 110.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    assert len(result) == 3
    for i in range(len(result) - 1):
        assert result[i]["end"] == result[i + 1]["start"]


# ── acceptance: first chapter start >= 0 ─────────────────────────

def test_first_chapter_starts_at_zero():
    """第一章 start >= 0。"""
    meta = _meta(chapters=[
        _chap(10, "第一章"),
        _chap(50, "第二章"),
    ])
    transcript = [
        _seg(0.0, 5.0, "a"),
        _seg(8.0, 12.0, "b"),
        _seg(45.0, 60.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    assert len(result) == 2
    # First chapter starts at its official start_time mapped to transcript index
    assert result[0]["start"] >= 0.0


# ── acceptance: last chapter end == transcript[-1].end ───────────

def test_last_chapter_end_matches_transcript():
    """最後一章 end == 逐字稿最後一段的 end。"""
    meta = _meta(chapters=[
        _chap(0, "第一章"),
        _chap(50, "第二章"),
    ])
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(25.0, 35.0, "b"),
        _seg(45.0, 60.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    assert len(result) == 2
    assert result[-1]["end"] == 60.0


# ── acceptance: source field ─────────────────────────────────────

def test_source_field_official():
    """官方章節的 source 欄位為 official。"""
    meta = _meta(chapters=[
        _chap(0, "第一章"),
        _chap(50, "第二章"),
    ])
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(25.0, 35.0, "b"),
        _seg(45.0, 60.0, "c"),
    ]
    result = split_chapters(meta, transcript)
    for ch in result:
        assert ch["source"] == "official"


def test_source_field_topic():
    """主題切分的 source 欄位為 topic。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_ok)
    for ch in result:
        assert ch["source"] == "topic"


# ── acceptance: bad JSON fallback ────────────────────────────────

def test_bad_json_falls_back_to_even_split():
    """主題切分回傳壞 JSON → 退回平均切分，不拋錯。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_bad_json)
    assert isinstance(result, list)
    assert len(result) > 0
    # All chapters should have valid structure
    for ch in result:
        assert "index" in ch
        assert "title" in ch
        assert "start" in ch
        assert "end" in ch
        assert "text" in ch
        assert "source" in ch


# ── acceptance: unordered start_index ────────────────────────────

def test_unordered_start_index_sorted():
    """主題切分回傳的 start_index 亂序 → 排序後才用。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_unordered)
    assert len(result) == 2
    # Chapters should be sorted by start time
    assert result[0]["start"] <= result[1]["start"]
    # Titles should match the sorted order: A (index 0) then B (index 5)
    assert result[0]["title"] == "A"
    assert result[1]["title"] == "B"


# ── acceptance: out of range start_index ────────────────────────

def test_out_of_range_start_index_falls_back():
    """主題切分回傳的 start_index 超出範圍 → 退回平均切分。"""
    result = split_chapters(_meta(title="測試"), TRANSCRIPT_10, llm_call=fake_llm_out_of_range)
    assert isinstance(result, list)
    assert len(result) > 0
    # Should not crash; falls back to even split


# ── acceptance: gap filling ──────────────────────────────────────

def test_no_gap_between_chapters():
    """有段落沒被任何章節覆蓋 → 補進前一章，不留空隙。"""
    transcript = [
        _seg(0.0, 5.0, "段落一"),
        _seg(5.0, 10.0, "段落二"),
        _seg(10.0, 15.0, "段落三"),
    ]
    chapters = [
        {"index": 0, "title": "第一章", "start": 0.0, "end": 5.0, "text": "段落一", "source": "topic"},
        {"index": 1, "title": "第二章", "start": 10.0, "end": 15.0, "text": "段落三", "source": "topic"},
    ]
    _fill_gaps(chapters, transcript)
    # Chapter 0 should now cover the gap (段落二 at time 5.0)
    assert chapters[0]["end"] == 10.0
    assert "段落二" in chapters[0]["text"]


def test_gap_text_goes_to_previous_chapter():
    """空隙文字補進前一章（而非後一章）。"""
    transcript = [
        _seg(0.0, 5.0, "段落一"),
        _seg(5.0, 10.0, "隱藏段落"),
        _seg(10.0, 15.0, "段落三"),
    ]
    chapters = [
        {"index": 0, "title": "第一章", "start": 0.0, "end": 5.0, "text": "段落一", "source": "topic"},
        {"index": 1, "title": "第二章", "start": 10.0, "end": 15.0, "text": "段落三", "source": "topic"},
    ]
    _fill_gaps(chapters, transcript)
    # 隱藏段落 should be in chapter 0 (previous), not chapter 1
    assert "隱藏段落" in chapters[0]["text"]
    assert "隱藏段落" not in chapters[1]["text"]


# ── internal function tests ──────────────────────────────────────

def test_strip_fence_removes_json_markers():
    """_strip_fence 剝除 ```json 圍籬。"""
    result = _strip_fence('```json\n[{"title": "A"}]\n```')
    assert result == '[{"title": "A"}]'


def test_strip_fence_no_fence():
    """_strip_fence 對無圍籬的文字不做改變。"""
    result = _strip_fence('[{"title": "A"}]')
    assert result == '[{"title": "A"}]'


def test_estimate_n_basic():
    """_estimate_n 回傳合理的章節數。"""
    n = _estimate_n(600.0, 20)  # 10 minutes, 20 segments
    assert 1 <= n <= 12


def test_estimate_n_short_video():
    """短影片的章節數受段數上限。"""
    n = _estimate_n(300.0, 4)  # 5 minutes, only 4 segments
    assert n <= 2


def test_even_split_basic():
    """_even_split 平均切分。"""
    result = _even_split(TRANSCRIPT_10, 2)
    assert len(result) == 2
    # Time continuity
    assert result[0]["end"] == result[1]["start"]
    # Last chapter end
    assert result[-1]["end"] == 20.0


def test_convert_official_filters_untitled():
    """_convert_official 過濾 <Untitled> 標題。"""
    chapters_in = [
        {"start_time": 0, "title": "<Untitled Chapter 1>"},
        {"start_time": 50, "title": "Real Chapter"},
    ]
    transcript = [
        _seg(0.0, 10.0, "a"),
        _seg(45.0, 60.0, "b"),
    ]
    result = _convert_official(chapters_in, transcript)
    assert len(result) == 1
    assert result[0]["title"] == "Real Chapter"
    assert "<" not in result[0]["title"]


def test_official_chapter_uses_midpoint_for_index():
    """官方章節時間落在字幕段之間時，用中點對應，不產生零長度章節。"""
    from youtube_summary.chapters import split_chapters
    meta = {"title": "t", "chapters": [
        {"start_time": 0, "end_time": 5, "title": "Intro"},
        {"start_time": 5, "end_time": 17, "title": "Main"},
        {"start_time": 17, "end_time": 19, "title": "End"}]}
    transcript = [
        {"start": 1.2,   "end": 3.36,   "text": "intro words"},
        {"start": 5.318, "end": 12.616, "text": "main words"},
        {"start": 16.881,"end": 18.881, "text": "end words"}]
    ch = split_chapters(meta, transcript, llm_call=lambda p: "[]")
    assert len(ch) == 3
    for c in ch:
        assert c["end"] > c["start"], f"{c['title']} 零長度: {c}"
        assert c["text"].strip(), f"{c['title']} text 為空"


def test_official_chapter_text_not_shifted():
    """每章 text 必須屬於它自己的時段，不可吃掉下一章的內容。"""
    from youtube_summary.chapters import split_chapters
    meta = {"title": "t", "chapters": [
        {"start_time": 0, "end_time": 5, "title": "A"},
        {"start_time": 5, "end_time": 17, "title": "B"},
        {"start_time": 17, "end_time": 19, "title": "C"}]}
    transcript = [
        {"start": 1.2,   "end": 3.36,   "text": "aaa"},
        {"start": 5.318, "end": 12.616, "text": "bbb"},
        {"start": 16.881,"end": 18.881, "text": "ccc"}]
    ch = split_chapters(meta, transcript, llm_call=lambda p: "[]")
    assert "aaa" in ch[0]["text"], f"A 沒拿到自己的 text: {ch[0]['text']!r}"
    assert "aaa" not in ch[1]["text"], f"B 吃掉了 A 的內容: {ch[1]['text']!r}"
    assert "bbb" in ch[1]["text"]
    assert "bbb" not in ch[2]["text"]



# ── 長影片分段切章（2026-12-04 方案 B）──────────────────────


def _make_segments(total_sec, seg_sec=5.0):
    """建出涵蓋 total_sec 的逐字稿段落。"""
    segs = []
    t = 0.0
    i = 0
    while t < total_sec:
        segs.append({"start": t, "end": min(t + seg_sec, total_sec), "text": f"第{i}句"})
        t += seg_sec
        i += 1
    return segs


def test_split_transcript_by_duration_cuts_after_crossing_threshold():
    """邊界落在「讓累積時長超過門檻的那一段結束處」。

    148 分鐘（8,901 秒）、每句 5 秒 → 應切成 8 段（7×1200 + 501 秒）。
    （2026-12-04 分段門檻從 30 分鐘降到 20 分鐘，段數從 5 變 8。）
    守的突變：把比較改成 >= 或固定秒數硬切 → 段數或長度會變。
    """
    from youtube_summary.chapters import _split_transcript_by_duration

    segs = _make_segments(8901)
    parts = _split_transcript_by_duration(segs)

    # 2026-12-04 分段門檻從 30 分鐘降到 20 分鐘（1200 秒）
    assert len(parts) == 8, f"應切 8 段，實際 {len(parts)}"
    for p in parts[:-1]:
        dur = p[-1]["end"] - p[0]["start"]
        assert 1200 <= dur <= 1210, f"前段應略超過 1200 秒，實際 {dur}"


def test_split_transcript_by_duration_no_loss_no_overlap():
    """段落之間不重疊、不遺漏，總句數不變。

    守的突變：start_idx 少加 1（重疊一句）或多加 1（漏一句）→ 總數不符。
    """
    from youtube_summary.chapters import _split_transcript_by_duration

    segs = _make_segments(9000, seg_sec=7.0)
    parts = _split_transcript_by_duration(segs)

    assert sum(len(p) for p in parts) == len(segs), "總句數必須一致"
    # 邊界：前一段最後一句的 end == 後一段第一句的 start
    for a, b in zip(parts, parts[1:]):
        assert a[-1]["end"] == b[0]["start"], "段落不得重疊"


def test_split_transcript_by_duration_short_video_single_part():
    """短於門檻的影片不切，回一段原封不動。

    守的突變：門檻判斷寫反 → 短影片被切成多段。
    """
    from youtube_summary.chapters import _split_transcript_by_duration

    segs = _make_segments(1200)          # 20 分鐘
    parts = _split_transcript_by_duration(segs)
    assert len(parts) == 1
    assert parts[0] == segs


def test_split_transcript_by_duration_merges_tiny_tail():
    """尾巴太短（< 60 秒）要併回前一段，不產出碎章節。

    守的突變：拿掉 min_tail_sec 判斷 → 會出現一個只有幾十秒的段。
    """
    from youtube_summary.chapters import _split_transcript_by_duration

    # 20 分鐘 = 1200 秒。1220 秒時尾巴 20 秒該併回第一段。
    segs = _make_segments(1220, seg_sec=5.0)
    parts = _split_transcript_by_duration(segs)
    assert len(parts) == 1, f"尾巴太短應併回，實際切成 {len(parts)} 段"


def test_segment_topic_split_merges_with_absolute_time(monkeypatch):
    """多段結果合併後，start/end 是整支影片的絕對秒數，index 連續。

    守的突變：合併時忘了加 offset → 每段的時間都是從 0 開始（重疊）。
    """
    from youtube_summary import chapters as C

    calls = []

    def fake_topic(transcript, n, llm_call, lang=None):
        calls.append(len(transcript))
        # 每段固定切成 2 章，時間取該段首尾
        mid = len(transcript) // 2
        return [
            {"index": 0, "title": "A", "start": transcript[0]["start"],
             "end": transcript[mid]["start"], "text": "", "source": "topic"},
            {"index": 1, "title": "B", "start": transcript[mid]["start"],
             "end": transcript[-1]["end"], "text": "", "source": "topic"},
        ]

    monkeypatch.setattr(C, "_topic_split", fake_topic)

    segs = _make_segments(5400, seg_sec=5.0)     # 90 分鐘 ÷ 1200 = 4.5 → 5 段
    merged = C._segment_topic_split(segs, lambda p: "")

    assert len(calls) == 5, f"應呼叫 5 次，實際 {len(calls)}"
    assert len(merged) == 10, f"5 段 × 2 章 = 10 章，實際 {len(merged)}"
    assert [c["index"] for c in merged] == list(range(10)), "index 必須連續"
    # 時間必須遞增（絕對座標）
    for a, b in zip(merged, merged[1:]):
        assert b["start"] >= a["start"], "時間軸必須單調遞增"
    assert merged[-1]["end"] == pytest.approx(5400, abs=6), "最後一章應到影片結尾"


def test_split_chapters_uses_segments_for_long_video(monkeypatch):
    """split_chapters 對長影片（> 30 分、無官方章節）走分段路徑。

    守的突變：把 duration > _SEGMENT_TARGET_SEC 的判斷拿掉
    → 長影片還是走單次 _topic_split，這條紅。
    """
    from youtube_summary import chapters as C

    seen = {}

    def fake_segment(transcript, llm_call, target_sec=None, lang=None):
        seen["segmented"] = True
        return [{"index": 0, "title": "X", "start": 0, "end": transcript[-1]["end"],
                 "text": "", "source": "topic"}]

    def fake_single(transcript, n, llm_call, lang=None):
        seen["single"] = True
        return []

    monkeypatch.setattr(C, "_segment_topic_split", fake_segment)
    monkeypatch.setattr(C, "_topic_split", fake_single)

    long_segs = _make_segments(5400)
    C.split_chapters({"title": "T", "chapters": ""}, long_segs, lambda p: "")
    assert seen.get("segmented") is True, "長影片必須走分段"
    assert seen.get("single") is None, "長影片不該走單次"


def test_split_chapters_short_video_unchanged(monkeypatch):
    """短影片（< 30 分）仍走原本的單次 _topic_split。

    守的突變：門檻判斷寫反 → 短影片被送去分段，這條紅。
    """
    from youtube_summary import chapters as C

    seen = {}

    def fake_segment(*a, **k):
        seen["segmented"] = True
        return []

    def fake_single(transcript, n, llm_call, lang=None):
        seen["single"] = True
        return [{"index": 0, "title": "X", "start": 0, "end": transcript[-1]["end"],
                 "text": "", "source": "topic"}]

    monkeypatch.setattr(C, "_segment_topic_split", fake_segment)
    monkeypatch.setattr(C, "_topic_split", fake_single)

    short = _make_segments(1200)      # 20 分鐘
    C.split_chapters({"title": "T", "chapters": ""}, short, lambda p: "")
    assert seen.get("single") is True, "短影片必須走單次"
    assert seen.get("segmented") is None, "短影片不該走分段"


def test_segment_topic_split_text_timed_uses_absolute_time(monkeypatch):
    """分段合併後，text_timed 的時間戳必須是影片的絕對秒數。

    這是 2026-12-04 抓到的真 bug：_topic_split 內部用平移後的 segs 產生
    text_timed，時間戳從 0 起算。第二段以後的摘要 prompt 會告訴模型
    「每句前面標了它在影片中的時間」，用相對時間會讓所有時間引用偏掉。

    守的突變：拿掉 text_timed=_timed_text(segs) 那行（沿用 ch 的舊值）
    → 這條紅。
    """
    from youtube_summary import chapters as C

    def fake_topic(transcript, n, llm_call, lang=None):
        # 回一章，涵蓋整段；故意讓 text_timed 用平移後的時間（模擬原行為）
        return [{
            "index": 0, "title": "A",
            "start": transcript[0]["start"],
            "end": transcript[-1]["end"],
            "text": "", "text_timed": "[00:00:00] 錯誤的相對時間",
            "source": "topic",
        }]

    monkeypatch.setattr(C, "_topic_split", fake_topic)

    segs = _make_segments(5400, seg_sec=5.0)     # 90 分鐘 ÷ 1200 = 4.5 → 5 段
    merged = C._segment_topic_split(segs, lambda p: "")

    # 第二段（offset 約 1200 秒）的章節，時間戳必須落在 00:20:xx 附近
    second = merged[1]
    assert "[00:20:" in second["text_timed"], (
        f"第二段的 text_timed 必須是絕對時間（00:20:xx），實際 {second['text_timed'][:60]!r}"
    )
    assert "錯誤的相對時間" != second["text_timed"], "不可沿用 _topic_split 的相對時間"


def test_segment_topic_split_keeps_every_segment(monkeypatch):
    """合併後各章 text 的總和必須等於原逐字稿（不漏字）。

    守的突變：segs 篩選條件寫錯（<= 寫成 < 之類）→ 邊界那一句會掉。
    """
    from youtube_summary import chapters as C

    calls = {"n": 0}

    def fake_topic(transcript, n, llm_call, lang=None):
        calls["n"] += 1
        # 每段切成 2 章，各半
        mid = len(transcript) // 2
        return [
            {"index": 0, "title": "A", "start": transcript[0]["start"],
             "end": transcript[mid]["start"], "text": "", "source": "topic"},
            {"index": 1, "title": "B", "start": transcript[mid]["start"],
             "end": transcript[-1]["end"], "text": "", "source": "topic"},
        ]

    monkeypatch.setattr(C, "_topic_split", fake_topic)

    segs = _make_segments(5400, seg_sec=5.0)
    merged = C._segment_topic_split(segs, lambda p: "")

    joined = "".join(c["text"] for c in merged)
    expected = "".join(s["text"] for s in segs)
    assert joined == expected, f"合併後字數不符（{len(joined)} vs {len(expected)}）"


def test_zero_length_chapter_skipped_not_dumping_whole_part(monkeypatch):
    """零長度章節要跳過，不能把整段塞進去。

    2026-12-04 盲審抓到的真 bug：LLM 回重複的 start_index 時，某章
    start == end，segs 篩選結果為空，舊的 `if not segs and part: segs = part`
    會把整個 30 分鐘（實測 2,205 字）塞進那一章，而且沒有報錯。

    守的突變：把那行 fallback 加回去 → 這條紅。
    """
    from youtube_summary import chapters as C

    def fake_topic(transcript, n, llm_call, lang=None):
        # 模擬 LLM 回重複索引：第一章正常，第二章 start==end
        mid = len(transcript) // 2
        return [
            {"index": 0, "title": "正常章", "start": transcript[0]["start"],
             "end": transcript[mid]["start"], "text": "", "source": "topic"},
            {"index": 1, "title": "零長度章", "start": transcript[mid]["start"],
             "end": transcript[mid]["start"], "text": "", "source": "topic"},
            {"index": 2, "title": "尾章", "start": transcript[mid]["start"],
             "end": transcript[-1]["end"], "text": "", "source": "topic"},
        ]

    monkeypatch.setattr(C, "_topic_split", fake_topic)

    segs = _make_segments(5400, seg_sec=5.0)     # 90 分鐘 → 3 段
    merged = C._segment_topic_split(segs, lambda p: "")

    # 零長度章節應該被跳過，總字數不該超過原逐字稿
    total = sum(len(c["text"]) for c in merged)
    expected = sum(len(s["text"]) for s in segs)
    assert total == expected, f"字數 {total} 不等於逐字稿 {expected}（零長度章節塞了重複內容）"
    titles = [c["title"] for c in merged]
    assert "零長度章" not in titles, "零長度章節應該被跳過"


def test_fill_gaps_also_updates_text_timed():
    """_fill_gaps 補進去的句子也要進 text_timed。

    2026-12-04 盲審抓到：摘要只讀 text_timed（summarize.py:123），
    _fill_gaps 只補 text，補進來的句子在摘要階段看不到。

    守的突變：拿掉 text_timed 那行 → 這條紅。
    """
    from youtube_summary.chapters import _fill_gaps

    transcript = [
        {"start": 0.0, "end": 5.0, "text": "第一句"},
        {"start": 5.0, "end": 10.0, "text": "中間句"},   # 這句在 gap 裡
        {"start": 10.0, "end": 15.0, "text": "第二句"},
    ]
    chapters = [
        {"index": 0, "title": "A", "start": 0.0, "end": 5.0,
         "text": "第一句", "text_timed": "[00:00:00] 第一句"},
        {"index": 1, "title": "B", "start": 10.0, "end": 15.0,
         "text": "第二句", "text_timed": "[00:00:10] 第二句"},
    ]

    _fill_gaps(chapters, transcript)

    assert "中間句" in chapters[0]["text"], "text 要補（既有行為）"
    assert "中間句" in chapters[0]["text_timed"], (
        "text_timed 也要補，否則摘要看不到這句"
    )
    assert chapters[0]["end"] == 10.0


def test_topic_split_skips_zero_length_chapters(monkeypatch):
    """單段路徑（_topic_split）也要跳過零長度章節。

    第二輪盲審抓到：多段路徑已修，但單段仍輸出 text="" 的零長度章節，
    照樣送進 summarize_all。

    守的突變：拿掉 _parse_llm_chapters 裡的 `if not segs: continue` → 這條紅。
    """
    from youtube_summary import chapters as C

    segs = _make_segments(600, seg_sec=5.0)     # 10 分鐘、120 句

    # LLM 回：0（正常）、60（正常）、60（重複索引 → 零長度）
    raw = '[{"title":"A","start_index":0},{"title":"B","start_index":60},{"title":"重複","start_index":60}]'
    result = C._parse_llm_chapters(raw, segs, {})

    assert result is not None
    assert len(result) == 2, f"重複索引那章應被跳過，實際 {len(result)} 章"
    assert all(c["text"] for c in result), "不該有 text 空的章節"
    assert [c["index"] for c in result] == [0, 1], "index 要連續"


def test_topic_split_falls_back_when_chapters_start_late(monkeypatch):
    """首章不從 0 起算時，經由 _topic_split 退化成 _even_split，涵蓋全文。

    第三輪盲審抓到的真問題：全重複索引 @10 時，_parse_llm_chapters 回
    單章（只含 transcript[10:]），前 50 秒的內容整個消失，而且從未退化。
    _even_split 保證涵蓋整份逐字稿。

    守的突變：拿掉 `if result[0]["start"] > transcript[0]["start"]: return None`
    → 這條紅（前段內容丟失）。
    """
    from youtube_summary import chapters as C

    segs = _make_segments(600, seg_sec=5.0)     # 10 分鐘、120 句
    total_chars = sum(len(s["text"]) for s in segs)

    def fake_llm(prompt):
        # 全重複索引，且從第 10 句開始 → 首章不從 0 起算
        return '[{"title":"A","start_index":10},{"title":"B","start_index":10}]'

    chapters = C._topic_split(segs, 3, fake_llm)

    assert chapters, "必須拿到可用章節"
    joined = "".join(c["text"] for c in chapters)
    assert len(joined) == total_chars, (
        f"退化後必須涵蓋全文（{len(joined)} vs {total_chars}），"
        "不可丟掉開頭段落"
    )
    assert chapters[0]["start"] == segs[0]["start"], "首章必須從 0 開始"


def test_topic_split_keeps_llm_chapters_when_starting_at_zero():
    """LLM 的切法從 0 起算時，採用它的結果，不退化。

    守的突變：把退化條件寫成「永遠 return None」→ 這條紅。
    """
    from youtube_summary import chapters as C

    segs = _make_segments(600, seg_sec=5.0)

    def fake_llm(prompt):
        return '[{"title":"甲","start_index":0},{"title":"乙","start_index":60}]'

    chapters = C._topic_split(segs, 2, fake_llm)

    assert len(chapters) == 2, f"應採用 LLM 的 2 章，實際 {len(chapters)}"
    assert [c["title"] for c in chapters] == ["甲", "乙"]


def test_even_split_has_text_timed():
    """退化路徑產出的章節必須有 text_timed。

    第四輪盲審抓到的功能回歸：第一輪補上「首章不從 0 → 退化 _even_split」
    之後，退化路徑的章節沒有 text_timed。摘要只讀 text_timed
    （summarize.py:123），少了它會退回純文字，但 prompt 仍宣稱
    「每句前面用 [hh:mm:ss] 標了時間」，模型只能猜。

    守的突變：拿掉 _even_split 的 text_timed 那行 → 這條紅。
    """
    from youtube_summary.chapters import _even_split

    segs = _make_segments(600, seg_sec=5.0)
    chapters = _even_split(segs, 3)

    assert len(chapters) == 3

    # 逐字比對：每章的 text_timed 必須等於「該章自己的 segments」逐句加時間戳。
    # 只驗「有欄位、以 [ 開頭、括號配對」是不夠的 —— 第五輪盲審用三個突變
    # 證明那種寬鬆斷言全綠：每章塞整份逐字稿、少第一句、時間戳改用 end。
    # 這行斷言讓那三個突變都變紅。
    from youtube_summary.chapters import _fmt_hms

    per = len(segs) // 3
    for k, c in enumerate(chapters):
        expected = "".join(
            f"[{_fmt_hms(seg['start'])}] {seg['text']}"
            for seg in segs[k * per:(k + 1) * per]
        )
        assert c["text_timed"] == expected, (
            f"章節 {k} 的 text_timed 與預期不符\n"
            f"  預期前 80 字: {expected[:80]!r}\n"
            f"  實際前 80 字: {c['text_timed'][:80]!r}"
        )


def test_topic_split_fallback_when_first_cue_shares_start_time():
    """首章檢查要用索引，不能用時間。

    第四輪盲審指出：transcript[0].start == transcript[1].start 時
    （vtt.py 註解明說會有同時開始的 cue），用時間比較會漏擋 @1 的首章，
    實測仍丟掉「第0句」。

    守的突變：把索引判斷改回時間比較 → 這條紅。
    """
    from youtube_summary import chapters as C

    # 前兩句時間完全相同
    segs = [
        {"start": 0.0, "end": 5.0, "text": "第0句"},
        {"start": 0.0, "end": 5.0, "text": "第1句"},
    ] + [{"start": i * 5.0, "end": (i + 1) * 5.0, "text": f"第{i}句"}
         for i in range(2, 20)]

    def fake_llm(prompt):
        return '[{"title":"漏掉第一句","start_index":1}]'

    chapters = C._topic_split(segs, 2, fake_llm)

    joined = "".join(c["text"] for c in chapters)
    assert "第0句" in joined, "首章從 @1 起算時必須退化，不能丟掉第0句"
    assert len(joined) == sum(len(s["text"]) for s in segs)


def test_short_video_single_chapter_has_text_timed():
    """逐字稿 <3 段時回單章，必須帶 text_timed。

    第五輪盲審指出：這是短影音會真實走到的路徑，摘要 prompt 宣稱
    「每句前面用 [hh:mm:ss] 標了時間」，但章節沒有 text_timed，
    模型只能猜時間。

    守的突變：拿掉 text_timed 那行 → 這條紅。
    """
    from youtube_summary.chapters import _fmt_hms, split_chapters

    segs = [
        {"start": 0.0, "end": 5.0, "text": "第一句"},
        {"start": 5.0, "end": 10.0, "text": "第二句"},
    ]

    chapters = split_chapters({"title": "短影片"}, segs)

    assert len(chapters) == 1
    expected = "".join(f"[{_fmt_hms(s['start'])}] {s['text']}" for s in segs)
    assert chapters[0]["text_timed"] == expected, (
        f"短影音單章必須有正確的 text_timed\n"
        f"  預期: {expected!r}\n"
        f"  實際: {chapters[0].get('text_timed')!r}"
    )
    # text 與 text_timed 去時間戳後要一致
    assert chapters[0]["text"] == "".join(s["text"] for s in segs)


def test_max_chapters_scales_with_duration():
    """章節上限按時長算：短片 12、148 分鐘 18、3 小時 22。

    2026-12-04 改動：原本固定 12 章。3 小時的聽證會 12 章等於每章 15 分鐘，
    太粗。改成每 8 分鐘一章為基準，下限 12、上限 30。

    守的突變：把 _max_chapters_for 改回固定 12 → 148 分與 3 小時兩條紅。
    """
    from youtube_summary.chapters import _max_chapters_for

    assert _max_chapters_for(30) == 12, "30 秒影片不該少於下限 12"
    assert _max_chapters_for(702) == 12, "11.7 分鐘應維持 12（下限）"
    assert _max_chapters_for(5940) == 12, "99 分鐘 = 12.375 章，取整 12"
    assert _max_chapters_for(8880) == 18, "148 分鐘 = 18.5 章，取整 18"
    assert _max_chapters_for(10800) == 22, "3 小時 = 22.5 章，取整 22"


def test_max_chapters_capped():
    """超長影片不會無限放大，上限 30。"""
    from youtube_summary.chapters import _max_chapters_for

    assert _max_chapters_for(10 * 3600) == 30, "10 小時仍應封頂 30"
