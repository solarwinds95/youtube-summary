"""VTT parsing and source selection tests."""

from __future__ import annotations

import os

import pytest

from youtube_summary.vtt import parse_vtt, pick_source, to_taiwan


# ── fixtures ────────────────────────────────────────────────────────

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def _read_fixture(name: str) -> str:
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as f:
        return f.read()


# ── parse_vtt ───────────────────────────────────────────────────────


def test_parse_vtt_auto_en_fixture(tmp_path) -> None:
    """auto_en.vtt：解析出 cue 列表，每項有 start/end/text。"""
    text = _read_fixture("auto_en.vtt")
    result = parse_vtt(text)
    assert isinstance(result, list)
    assert len(result) >= 3
    # 第一個 cue 的時間正確
    assert result[0]["start"] == 1.2
    assert result[0]["end"] == 3.36


def test_parse_vtt_position_mark_ignored(tmp_path) -> None:
    """位置標記 align:start position:0% 被忽略。"""
    text = _read_fixture("auto_en.vtt")
    result = parse_vtt(text)
    # text 中不應該出現位置標記相關的亂碼
    for cue in result:
        assert "align" not in cue["text"], f"位置標記未被忽略: {cue['text']!r}"


def test_parse_vtt_note_block_ignored(tmp_path) -> None:
    """真 NOTE 區塊要被丟棄；用 note_blocks.vtt fixture 做精確斷言。"""
    r = parse_vtt(_read_fixture("note_blocks.vtt"))
    assert len(r) == 2, f"got {len(r)} cues: {[c['text'] for c in r]}"
    assert [c["text"] for c in r] == ["第一句", "第二句"]


def test_parse_vtt_c_brackets_removed(tmp_path) -> None:
    """<c> 標籤被清除，但內容保留。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<c>hello</c> world\n")
    assert r[0]["text"] == "hello world", repr(r[0]["text"])
    assert "<" not in r[0]["text"]


def test_parse_vtt_time_stamp_removed(tmp_path) -> None:
    """<00:00:01.200> 時間戳記被清除，且相鄰詞不被黏住。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nword<00:00:01.200>next\n")
    assert r[0]["text"] == "word next", repr(r[0]["text"])


def test_parse_vtt_duplicate_row_merged(tmp_path) -> None:
    """自動字幕重複行被合併：結果 cue 數 < 檔案實際 cue 数。"""
    text = _read_fixture("auto_en.vtt")
    result = parse_vtt(text)
    # 檔案有 5 個時間行，結果應該少於 5
    assert len(result) < 5, f"重複行未合併，cue 數 = {len(result)} (檔案有 5 個時間行)"


def test_parse_vtt_short_time_format(tmp_path) -> None:
    """short_time.vtt：01:23.456 → start == 83.456。"""
    text = _read_fixture("short_time.vtt")
    result = parse_vtt(text)
    assert len(result) == 2   # short_time.vtt 有 2 個 cue
    assert result[0]["start"] == 83.456


def test_parse_vtt_zh_tw_fixture(tmp_path) -> None:
    """ted_zh_tw.vtt：人工字幕標頭、時間格式正確。

    工單驗收要求「cue 數正確」，所以斷言精確數量與內容，不是只驗 >= 1。
    """
    text = _read_fixture("ted_zh_tw.vtt")
    result = parse_vtt(text)
    assert len(result) == 2, f"應為 2 個 cue，得到 {len(result)}"
    assert result[0]["text"] == "今天我要談一個重要的專案"
    assert result[0]["start"] == 0.0
    assert result[0]["end"] == 3.0
    assert result[1]["text"] == "這個軟體改變了我們的資料庫架構"


# ── pick_source ─────────────────────────────────────────────────────


def test_pick_source_has_subtitles_zh_tw(tmp_path) -> None:
    """有 subtitles['zh-TW'] → kind == 'manual'."""
    meta = {"subtitles": {"zh-TW": [{"language": "zh-TW"}]}, "automatic_captions": {}}
    result = pick_source(meta)
    assert result["kind"] == "manual"


def test_pick_source_has_automatic_captions_en(tmp_path) -> None:
    """只有 automatic_captions['en'] → kind == 'auto'."""
    meta = {"subtitles": {}, "automatic_captions": {"en": [{"language": "en"}]}}
    result = pick_source(meta)
    assert result["kind"] == "auto"


def test_pick_source_ignores_description():
    """說明欄再長也不當文字來源——應回 whisper。"""
    meta = {
        "subtitles": {},
        "automatic_captions": {},
        "description": "這是一段很長的說明欄。" * 50,   # 遠超 200 字元
    }
    src = pick_source(meta)
    assert src["kind"] == "whisper", f"應回 whisper，得 {src}"


def test_pick_source_empty_meta_is_whisper(tmp_path) -> None:
    """空 dict → kind == 'whisper'."""
    meta = {}
    result = pick_source(meta)
    assert result["kind"] == "whisper"


def test_pick_source_languages(tmp_path) -> None:
    """語言偏好：中文片 zh-TW > zh-Hant/zh，英文片 en。"""
    # 中文人工字幕優先
    meta = {"subtitles": {"zh-TW": [{"language": "zh-TW"}]}}
    result = pick_source(meta)
    assert result["kind"] == "manual"
    assert result["lang"] == "zh-TW"

    # 英文自動字幕
    meta2 = {"subtitles": {}, "automatic_captions": {"en": [{"language": "en"}]}}
    result2 = pick_source(meta2)
    assert result2["kind"] == "auto"
    assert result2["lang"] == "en"


# ── to_taiwan ───────────────────────────────────────────────────────


def test_to_taiwan_cn_keeps_term(tmp_path) -> None:
    """to_taiwan('項目', 'zh-CN') == '專案'。"""
    result = to_taiwan("項目", "zh-CN")
    assert result == "專案"


def test_to_taiwan_tw_converts_terms(tmp_path) -> None:
    """標成 zh-TW 也會轉——標籤不可信，opencc 對繁體 idempotent。

    2026-12-03 改：原本 zh-TW/zh-Hant 原樣回傳，但 YouTube 會把簡體字幕
    標成 zh-Hant（實測 7dFc67U5fRY），照標籤跳過就漏轉。

    「項目 → 專案」是 s2twp 的台灣用詞轉換，對繁體輸入也會發生，
    而且那正是我們要的。
    """
    result = to_taiwan("項目", "zh-TW")
    assert result == "專案"


def test_to_taiwan_cn_nums_to_tw(tmp_path) -> None:
    """to_taiwan('軟件 數據庫', 'zh-CN') == '軟體 資料庫'。"""
    result = to_taiwan("軟件 數據庫", "zh-CN")
    assert result == "軟體 資料庫"


def test_to_taiwan_tw_no_change(tmp_path) -> None:
    """to_taiwan('專案', 'zh-TW') == '專案'（已是繁體，不動）。"""
    result = to_taiwan("專案", "zh-TW")
    assert result == "專案"


# ── 突變測試揭露的覆蓋缺口（2026-11-20 補）────────────────────

def test_parse_vtt_consecutive_but_different_not_merged() -> None:
    """時間相接不代表重複：內容不同就要保持分開。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n第一句\n\n"
        "00:00:02.000 --> 00:00:03.000\n第二句\n\n"
        "00:00:03.000 --> 00:00:04.000\n第三句\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 3, f"不該合併，得到 {len(result)}"
    assert [c["text"] for c in result] == ["第一句", "第二句", "第三句"]


def test_parse_vtt_header_lines_skipped() -> None:
    """WEBVTT / Kind: / Language: 不得變成 cue。"""
    vtt = (
        "WEBVTT\nKind: captions\nLanguage: zh-TW\n\n"
        "00:00:01.000 --> 00:00:02.000\n真字幕"
    )
    result = parse_vtt(vtt)
    assert len(result) == 1
    assert result[0]["text"] == "真字幕"
    joined = " ".join(c["text"] for c in result)
    assert "WEBVTT" not in joined
    assert "Kind:" not in joined
    assert "Language:" not in joined


def test_parse_vtt_note_between_cues_skipped() -> None:
    """NOTE 出現在 cue 之間時，註解文字不得混進字幕。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n字幕一\n\n"
        "NOTE 這段註解不該混進字幕\n\n"
        "00:00:03.000 --> 00:00:04.000\n字幕二\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 2, f"得到 {[c['text'] for c in result]}"
    assert result[0]["text"] == "字幕一"
    assert result[1]["text"] == "字幕二"
    assert "註解" not in " ".join(c["text"] for c in result)


def test_parse_vtt_hours_component() -> None:
    """非零小時必須正確換算（現有測試全是 00:xx）。"""
    assert parse_vtt("WEBVTT\n\n01:00:00.000 --> 01:00:01.000\nx")[0]["start"] == 3600.0
    assert parse_vtt("WEBVTT\n\n01:30:00.000 --> 01:30:01.000\nx")[0]["start"] == 5400.0
    assert parse_vtt("WEBVTT\n\n02:15:30.500 --> 02:15:31.000\nx")[0]["start"] == 8130.5


def test_parse_vtt_short_time_minutes() -> None:
    """短格式 MM:SS.mmm 的分鐘要換算成秒。"""
    assert parse_vtt("WEBVTT\n\n05:30.100 --> 05:31.000\nx")[0]["start"] == 330.1
    assert parse_vtt("WEBVTT\n\n10:00.000 --> 10:01.000\nx")[0]["start"] == 600.0


def test_to_taiwan_zh_tw_still_calls_opencc(monkeypatch) -> None:
    """zh-TW 也要走 opencc——標籤不可信（2026-12-03 改）。

    守的突變：把 to_taiwan 內「zh-TW/zh-Hant 原樣回傳」加回去 → 這條紅。
    """
    import youtube_summary.vtt as m

    called = []

    def fake(text):
        called.append(text)
        return "已轉換"

    monkeypatch.setattr(m, "_to_taiwan_opencc", fake)
    assert to_taiwan("專案與軟體", "zh-TW") == "已轉換"
    assert called == ["專案與軟體"]


def test_to_taiwan_zh_hant_converts_simplified_content(monkeypatch) -> None:
    """真實案例：標成 zh-Hant 但內容是簡體，必須轉。

    這是 2026-12-03 的實際 bug：影片 7dFc67U5fRY 字幕標 zh-Hant、
    內容是「全球资本抛弃印尼」，to_taiwan 照標籤跳過，標題留在簡體。
    """
    result = to_taiwan("全球资本抛弃印尼", "zh-Hant")
    assert result == "全球資本拋棄印尼", f"實際 {result!r}"


def test_parse_vtt_timing_line_flushes_previous_cue() -> None:
    """新的時間行必須先把上一句收好，不能把兩句黏在一起。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n第一句\n"
        "00:00:03.000 --> 00:00:04.000\n第二句\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 2, f"應為 2 個 cue，得到 {len(result)}: {[c['text'] for c in result]}"
    assert result[0]["text"] == "第一句"
    assert result[1]["text"] == "第二句"
    assert result[0]["end"] == 2.0
    assert result[1]["start"] == 3.0


def test_parse_vtt_missing_end_time_raises() -> None:
    """缺 end 時間是格式錯誤，必須 raise，不能靜默回空 list。"""
    with pytest.raises(ValueError):
        parse_vtt("WEBVTT\n\n00:00:01.000 -->\n沒有結束時間\n")


# ── Haiku 第三輪盲審找到的問題（2026-11-20）─────────────────

def test_merge_does_not_join_distant_identical_text() -> None:
    """相隔很遠的相同文字不得合併。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n好\n\n"
        "00:00:50.000 --> 00:00:51.000\n好\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 2, f"被誤合併: {[(c['text'], c['start'], c['end']) for c in result]}"


def test_merge_does_not_join_substring_words() -> None:
    """子字串不得被當成重複（'went' 不是 'we went there' 的延續）。"""
    for prev, curr in [
        ("the cat sat", "a"),
        ("we went there", "went"),
    ]:
        vtt = (
            f"WEBVTT\n\n"
            f"00:00:01.000 --> 00:00:02.000\n{prev}\n\n"
            f"00:00:04.000 --> 00:00:05.000\n{curr}\n"
        )
        result = parse_vtt(vtt)
        assert len(result) == 2, f"{prev!r} + {curr!r} 被誤合併: {[c['text'] for c in result]}"


def test_merge_joins_contiguous_repeated_tail() -> None:
    """真實自動字幕：時間相接且後句重複前句尾詞 → 合併。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:05.318 --> 00:00:07.974\n"
        "the cool thing is that they have really...\n\n"
        "00:00:07.974 --> 00:00:12.616\n"
        "really really long trunks\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 1, f"應合併為 1，得到 {[c['text'] for c in result]}"
    assert result[0]["start"] == 5.318
    assert result[0]["end"] == 12.616


def test_parse_vtt_rejects_end_before_start() -> None:
    """end < start 是格式錯誤，必須 raise。"""
    with pytest.raises(ValueError):
        parse_vtt("WEBVTT\n\n00:00:05.000 --> 00:00:01.000\n倒置\n")


def test_parse_vtt_allows_more_than_23_hours() -> None:
    """小時無上限：長時間錄影的字幕可能超過 23 小時。"""
    assert parse_vtt("WEBVTT\n\n100:00:01.000 --> 100:00:02.000\nx")[0]["start"] == 360001.0


def test_parse_vtt_preserves_order_for_equal_starts() -> None:
    """同一個 start 的多個 cue 必須保留原文件順序。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:03.000\nX first\n\n"
        "00:00:01.000 --> 00:00:02.000\nY second\n"
    )
    assert [c["text"] for c in parse_vtt(vtt)] == ["X first", "Y second"]


def test_parse_vtt_blank_cue_is_dropped() -> None:
    """只有時間行、沒有文字的 cue 不得出現在結果裡。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n字幕\n\n"
        "00:00:03.000 --> 00:00:04.000\n\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 1, f"空 cue 未被丟棄: {result}"
    assert result[0]["text"] == "字幕"


def test_to_taiwan_propagates_opencc_failure(monkeypatch) -> None:
    """opencc 非零退出時必須 raise，不能靜默回傳原文。"""

    import youtube_summary.vtt as m

    class FakeResult:
        returncode = 1
        stdout = ""
        stderr = "boom"

    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: FakeResult())
    with pytest.raises(RuntimeError):
        m._to_taiwan_opencc("項目")


# ── Haiku 第四輪盲審：合併時內容遺失 ─────────────────────

def test_merge_preserves_both_sides_content() -> None:
    """合併必須保留兩邊獨有的詞，不能只取一邊。

    早期實作直接 `prev["text"] = cue["text"]` 或反向賦值，會讓其中一邊
    獨有的詞永久消失。真實的自動字幕是「後句 = 前句尾 + 新內容」，
    兩邊都有對方沒有的部分。
    """
    cases = [
        ("alpha beta gamma", "gamma delta epsilon zeta", ["alpha", "beta", "delta", "epsilon", "zeta"]),
        ("one two three four five", "five six", ["one", "two", "three", "four", "six"]),
    ]
    for first, second, required in cases:
        vtt = (
            "WEBVTT\n\n"
            f"00:00:01.000 --> 00:00:02.000\n{first}\n\n"
            f"00:00:02.000 --> 00:00:03.000\n{second}\n"
        )
        result = parse_vtt(vtt)
        assert len(result) == 1, f"應合併，得到 {[c['text'] for c in result]}"
        merged = result[0]["text"]
        for word in required:
            assert word in merged, f"{word!r} 在合併後遺失: {merged!r}"


def test_merge_preserves_time_span() -> None:
    """合併後必須覆蓋兩段的完整時間。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nfirst part\n\n"
        "00:00:02.000 --> 00:00:05.000\npart done\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 1
    assert result[0]["start"] == 1.0
    assert result[0]["end"] == 5.0


def test_merge_works_for_chinese_captions() -> None:
    """中文自動字幕也要能合併（CJK 必須逐字分詞）。"""
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n今天我們去看海\n\n"
        "00:00:02.000 --> 00:00:03.000\n看海很好\n"
    )
    result = parse_vtt(vtt)
    assert len(result) == 1, f"中文重複尾字未被合併: {[c['text'] for c in result]}"
    merged = result[0]["text"]
    assert "今天我們" in merged, f"前半內容遺失: {merged!r}"
    assert "很好" in merged, f"後半內容遺失: {merged!r}"


def test_merge_concatenates_and_loses_nothing() -> None:
    """合併永遠不能丟字；最壞情況只是把兩句接在一起。

    詞重疊無法區分「真重複尾詞」與「兩句碰巧有一詞相接」，因此一律
    採取拼接而非擇一：多接一句是可接受的，丟字不是。
    """
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nI think so\n\n"
        "00:00:02.000 --> 00:00:03.000\nso what do you think\n"
    )
    result = parse_vtt(vtt)
    merged = " ".join(c["text"] for c in result)
    for fragment in ("I think", "what do you", "think"):
        assert fragment in merged, f"{fragment!r} 遺失: {merged!r}"


def test_note_that_is_body_not_comment():
    """NOTE 開頭的正文（跟在時間軸後）必須保留。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nNOTE that this matters\n")
    assert len(r) == 1, f"got {len(r)} cues"
    assert "NOTE that this matters" in r[0]["text"]


def test_note_block_still_dropped():
    """真正的 NOTE 區塊（無時間軸）要丟掉。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\nNOTE\n這是註解\n\n00:00:01.000 --> 00:00:02.000\n正文\n")
    assert len(r) == 1, f"got {len(r)} cues"
    assert r[0]["text"] == "正文"


def test_translator_credit_dropped():
    """cue 0 的譯者署名要濾掉。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n譯者: 若晨 莊\n\n00:00:02.000 --> 00:00:03.000\n正文\n")
    assert len(r) == 1, f"got {len(r)} cues: {[c['text'] for c in r]}"
    assert r[0]["text"] == "正文"


def test_translator_text_in_body_kept():
    """含署名的正文要保留。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n譯者說這部片很好看\n")
    assert len(r) == 1
    assert r[0]["text"] == "譯者說這部片很好看"


def test_three_consecutive_cues_merge():
    """3 個連續 cue 不能 TypeError（合併與否看詞重疊，見工單）。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nabc\n\n00:00:02.000 --> 00:00:03.000\nbcd\n\n00:00:03.000 --> 00:00:04.000\ncde\n")
    # 這裡只驗不拋 TypeError，不驗合併數量
    assert isinstance(r, list), f"got {type(r)}"
    assert len(r) >= 1, f"got {len(r)} cues"


def test_note_dropped_only_outside_cue():
    """NOTE 在 cue 外（pending is None）才當註解；在 cue 內是正文。"""
    from youtube_summary.vtt import parse_vtt

    # cue 外：註解區塊
    r1 = parse_vtt("WEBVTT\n\nNOTE\n註解內容\n\n00:00:01.000 --> 00:00:02.000\n正文A\n")
    assert len(r1) == 1, f"真 NOTE 應丟棄，got {len(r1)}"
    assert r1[0]["text"] == "正文A"

    # cue 內：正文
    r2 = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nNOTE 這是正文\n")
    assert len(r2) == 1, f"cue 內的 NOTE 應保留，got {len(r2)}"
    assert "NOTE" in r2[0]["text"]


def test_credit_position_limit():
    """署名只檢查前兩個 cue；第三個之後即使像署名也保留。"""
    from youtube_summary.vtt import parse_vtt

    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n正文一\n\n"
        "00:00:02.000 --> 00:00:03.000\n正文二\n\n"
        "00:00:03.000 --> 00:00:04.000\n譯者: 若晨 莊\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 3, f"第三個 cue 的署名應保留，got {len(r)}"
    assert r[2]["text"] == "譯者： 若晨 莊"


def test_credit_punct_means_body():
    """署名格式但含中文標點 → 視為正文保留。"""
    from youtube_summary.vtt import parse_vtt

    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n字幕: 顯示異常，請重新整理\n")
    assert len(r) == 1, f"含標點應保留，got {len(r)}"
    assert "顯示異常" in r[0]["text"]


def test_multiline_credit_is_body():
    """多行 cue（署名 + 正文）必須整段保留，不可只濾署名行。"""
    from youtube_summary.vtt import parse_vtt
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n譯者: 若晨 莊\n本片探討生態\n"
    r = parse_vtt(vtt)
    assert len(r) == 1, f"多行 cue 不可濾掉，got {len(r)}"
    assert "本片探討生態" in r[0]["text"]


def test_merge_requires_word_overlap():
    """合併需要完整詞重疊，不是任意字元重疊。"""
    from youtube_summary.vtt import parse_vtt
    # abc/bcd 只重疊 2 字元，英文無空白 → 不算詞重疊 → 不合併
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nabc\n\n00:00:02.000 --> 00:00:03.000\nbcd\n"
    r = parse_vtt(vtt)
    assert len(r) == 2, f"無詞重疊不應合併，got {len(r)} cue"


def test_merge_needs_two_words_when_gap_exists():
    """重疊只有 1 個詞時，時間必須相接才合併；有 gap 就不合併。"""
    from youtube_summary.vtt import parse_vtt

    # 重疊 1 詞（really），但時間有 gap → 不合併
    vtt_gap = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nthey have really\n\n"
        "00:00:05.000 --> 00:00:06.000\nreally long trunks\n"
    )
    r = parse_vtt(vtt_gap)
    assert len(r) == 2, f"有 gap 且只重疊 1 詞，不應合併，got {len(r)}"

    # 重疊 1 詞（really），時間相接 → 合併
    vtt_contig = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nthey have really\n\n"
        "00:00:02.000 --> 00:00:03.000\nreally long trunks\n"
    )
    r2 = parse_vtt(vtt_contig)
    assert len(r2) == 1, f"相接且重疊 1 詞，應合併，got {len(r2)}"


def test_merge_needs_two_words_overlap():
    """兩詞重疊時，即使有小 gap 也合併。"""
    from youtube_summary.vtt import parse_vtt

    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nthe cool thing they have really long\n\n"
        "00:00:02.500 --> 00:00:03.000\nreally long trunks here\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 1, f"兩詞重疊（really long）應合併，got {len(r)}"


def test_one_word_overlap_needs_strict_gap():
    """重疊 1 詞時，gap 必須 < 0.1 秒才合併。"""
    from youtube_summary.vtt import parse_vtt

    # gap = 0.3（在 0.1~0.5 之間）→ 不合併
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nthey have really\n\n"
        "00:00:02.300 --> 00:00:03.000\nreally long trunks\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 2, f"單詞重疊 + gap 0.3 應不合併，got {len(r)}"


def test_one_word_overlap_with_tiny_gap_merges():
    """重疊 1 詞 + gap < 0.1 → 合併。"""
    from youtube_summary.vtt import parse_vtt

    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nthey have really\n\n"
        "00:00:02.050 --> 00:00:03.000\nreally long trunks\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 1, f"單詞重疊 + gap 0.05 應合併，got {len(r)}"


def test_two_word_overlap_allows_wider_gap():
    """重疊 2 詞時，gap 到 0.5 仍合併。"""
    from youtube_summary.vtt import parse_vtt

    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\nthey have really long\n\n"
        "00:00:02.500 --> 00:00:03.000\nreally long trunks\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 1, f"兩詞重疊 + gap 0.5 應合併，got {len(r)}"


def test_cjk_single_char_overlap_not_merged():
    """中文單字重疊不合併（工單 280 行）。"""
    from youtube_summary.vtt import parse_vtt

    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n我很好\n\n"
        "00:00:02.000 --> 00:00:03.000\n好吃\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 2, f"中文單字重疊應不合併，got {len(r)}: {[c['text'] for c in r]}"


def test_cjk_two_char_overlap_merges():
    """中文兩字重疊要合併（工單要求）。"""
    from youtube_summary.vtt import parse_vtt

    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n我們去公園散步\n\n"
        "00:00:02.000 --> 00:00:03.000\n散步很好玩\n"
    )
    r = parse_vtt(vtt)
    assert len(r) == 1, f"中文兩字重疊應合併，got {len(r)}"
    assert "散步" in r[0]["text"]


def test_four_digit_millis_raises():
    """毫秒 4 位數要抛 ValueError（工單 210 行）。"""
    import pytest as _pytest

    from youtube_summary.vtt import parse_vtt

    with _pytest.raises(ValueError):
        parse_vtt("WEBVTT\n\n00:00:01.0000 --> 00:00:02.000\nx\n")


def test_tag_removal_does_not_add_space_between_cjk():
    """清除標籤後不可在中文之間插入空格。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n中文<00:00:01.000>字幕\n")
    assert r[0]["text"] == "中文字幕", repr(r[0]["text"])


def test_tag_removal_keeps_english_words_separated():
    """清除標籤後英文詞之間要有空格。"""
    from youtube_summary.vtt import parse_vtt
    vtt = (
        "WEBVTT\n\n"
        "00:00:12.616 --> 00:00:15.000\n"
        "<00:00:12.616><c>And</c><00:00:12.800><c>that's</c><00:00:13.000><c>cool</c>\n"
    )
    assert parse_vtt(vtt)[0]["text"] == "And that's cool"


def test_math_expression_preserved():
    """工單突變 #9 殺手：數學式不能被當 HTML 清掉。"""
    from youtube_summary.vtt import parse_vtt
    r = parse_vtt("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nif a < b > c then\n")
    assert r[0]["text"] == "if a < b > c then", repr(r[0]["text"])


def test_long_colon_text_is_body():
    """工單突變 #13 殺手：冒號後超過 20 字不是署名。"""
    from youtube_summary.vtt import parse_vtt
    long_tail = "這是一段很長的說明文字超過二十個字所以不是署名"
    r = parse_vtt(f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n譯者: {long_tail}\n")
    assert len(r) == 1, f"長文不該被當署名刪掉，got {len(r)}"
    assert long_tail in r[0]["text"]


def test_out_of_order_cues_sorted():
    """工單突變 #29 殺手：亂序輸入必須依 start 遞增排序。"""
    from youtube_summary.vtt import parse_vtt
    vtt = (
        "WEBVTT\n\n"
        "00:00:03.000 --> 00:00:04.000\n第三句\n\n"
        "00:00:01.000 --> 00:00:02.000\n第一句\n\n"
        "00:00:02.000 --> 00:00:03.000\n第二句\n"
    )
    r = parse_vtt(vtt)
    assert [c["text"] for c in r] == ["第一句", "第二句", "第三句"], [c["text"] for c in r]


def test_pick_source_subtitles_list_of_str():
    """subtitles 是 list[str] 型時要回 manual（工單要求兩種形狀都支援）。"""
    from youtube_summary.vtt import pick_source
    r = pick_source({"subtitles": ["zh-TW"]})
    assert r["kind"] == "manual", r
    assert r["lang"] == "zh-TW", r


def test_pick_source_string_entry_with_ext_substring_no_crash():
    """subtitles 是 list[str] 且字串含 'ext' 子字串時不能抛 TypeError。"""
    from youtube_summary.vtt import pick_source
    r = pick_source({"subtitles": ["text-ext"]})
    assert "kind" in r, r
    # 'text-ext' 不是合法語言代碼，走 fallback
    assert r["kind"] == "whisper", r


def test_pick_source_manual_any_lang_beats_auto():
    """任何人工作者字幕都比自動字幕優先（工單原則：有 subtitles 就用 manual）。"""
    from youtube_summary.vtt import pick_source
    r = pick_source({"subtitles": ["en"], "automatic_captions": ["zh-TW"]})
    assert r["kind"] == "manual", r


def test_pick_source_auto_only_still_returns_auto():
    """只有自動字幕時要回 auto（回歸測試：seam 2 曾弄壞這條）。"""
    from youtube_summary.vtt import pick_source
    r = pick_source({"automatic_captions": ["zh-TW"]})
    assert r["kind"] == "auto", r
    assert r["lang"] == "zh-TW", r


def test_opencc_missing_raises_runtime_error(monkeypatch):
    """opencc 不存在時要抛 RuntimeError（工單第 288 行）。"""
    import pytest as _pytest
    import youtube_summary.vtt as vtt

    monkeypatch.setattr(
        vtt, "_OPENCC_ARGS", ("/nonexistent/opencc", "-c", "s2twp.json")
    )
    with _pytest.raises(RuntimeError):
        vtt.to_taiwan("项目", "zh-CN")


def test_parse_vtt_punct_normalized():
    text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n很好,我們在公園\n"
    result = parse_vtt(text)
    assert len(result) == 1
    full = result[0]["text"]
    assert "，" in full
    assert "," not in full


# ── 非逐字稿軌要排除（2026-12-04）─────────────────────────

def test_pick_source_ignores_live_chat():
    """只有 live_chat 時要退回 whisper，不能當成 manual 字幕。

    2026-12-04 實測 PTN7NnNhSUs（61 分鐘直播）：subtitles 只有 live_chat，
    pick_source 把它選成 manual，parse_vtt 解析出 0 段，整支失敗。

    守的突變：把 _NON_TRANSCRIPT_LANGS 的過濾拿掉 → 這條紅。
    """
    meta = {
        "subtitles": {"live_chat": [{"ext": "json"}]},
        "automatic_captions": {},
    }
    src = pick_source(meta, source_lang="zh")
    assert src["kind"] == "whisper", f"應退回 whisper，實際 {src}"


def test_pick_source_live_chat_does_not_shadow_real_subtitle():
    """有 live_chat 也有真實字幕時，要用真實字幕。"""
    meta = {
        "subtitles": {"live_chat": [{"ext": "json"}], "zh-Hant": [{"ext": "vtt"}]},
        "automatic_captions": {},
    }
    src = pick_source(meta, source_lang="zh")
    assert src["kind"] == "manual"
    assert src["lang"] == "zh-Hant", f"應選 zh-Hant，實際 {src}"


# ── 工單 10 新增：to_taiwan 語言感知與 langs import ──


def test_to_taiwan_ja_not_converted():
    """守 MUTATE: to_taiwan source_lang="ja" 時日文漢字不轉換。"""
    from youtube_summary.vtt import to_taiwan
    result = to_taiwan("日本語のテスト", "ja")
    assert result == "日本語のテスト", f"日文不應被轉換，實際 {result!r}"


def test_to_taiwan_ko_not_converted():
    """守 MUTATE: to_taiwan source_lang="ko" 時韓文不轉換。"""
    from youtube_summary.vtt import to_taiwan
    result = to_taiwan("안녕하세요", "ko")
    assert result == "안녕하세요", f"韓文不應被轉換，實際 {result!r}"


def test_to_taiwan_en_not_converted():
    """守 MUTATE: to_taiwan source_lang="en" 時英文不轉換。"""
    from youtube_summary.vtt import to_taiwan
    result = to_taiwan("hello world", "en")
    assert result == "hello world", f"英文不應被轉換，實際 {result!r}"


def test_map_track_lang_imported_from_langs():
    """守 MUTATE: map_track_lang 可從 langs.py import。"""
    from youtube_summary.langs import map_track_lang
    assert callable(map_track_lang)
    assert map_track_lang("zh-TW") == "zh"
    assert map_track_lang("en-US") == "en"


def test_resolve_explicit_source_imported_from_langs():
    """守 MUTATE: resolve_explicit_source 可從 langs.py import。"""
    from youtube_summary.langs import resolve_explicit_source
    assert callable(resolve_explicit_source)
    assert resolve_explicit_source(None, None) is None
    assert resolve_explicit_source("zh-TW", None) == "zh"


def test_to_taiwan_empty_string():
    """守 MUTATE: to_taiwan 空字串輸入回傳空字串。"""
    from youtube_summary.vtt import to_taiwan
    result = to_taiwan("", "zh")
    assert result == "", f"空字串應回傳空，實際 {result!r}"


def test_to_taiwan_whitespace_only():
    """守 MUTATE: to_taiwan 僅空白輸入回傳原樣。"""
    from youtube_summary.vtt import to_taiwan
    result = to_taiwan("   ", "zh")
    assert result == "   ", f"空白字串應回傳原樣，實際 {result!r}"


def test_to_taiwan_mixed_cjk_latin():
    """守 MUTATE: to_taiwan 混合 C 與 Latin 內容。"""
    from youtube_summary.vtt import to_taiwan
    result = to_taiwan("軟件 hello 世界", "zh")
    assert "hello" in result, f"英文應保留，實際 {result!r}"
    assert "軟體" in result or "世界" in result, f"CJK 應有轉換，實際 {result!r}"


def test_preferred_langs_for_known_languages():
    """守 MUTATE: preferred_table_wrong。7 種語言都有偏好表。"""
    from youtube_summary.vtt import preferred_langs_for

    # zh 必須繁中優先：zh-TW 排第一，zh-Hans 必須在 zh-TW/zh-Hant/zh-HK 之後
    zh = preferred_langs_for("zh")
    assert zh[0] == "zh-TW"
    assert zh.index("zh-Hans") > zh.index("zh-Hant")

    # 除 zh 外，每張表都以 -orig 開頭（2026-12-07 實測：裸碼常回 HLS/HTML 而非 VTT）
    for lang in ("en", "ko", "ja", "de", "fr", "nl"):
        table = preferred_langs_for(lang)
        assert table[0] == f"{lang}-orig", f"{lang} 表的第一項必須是 {lang}-orig"

    # ko / ja / en 的裸碼保留在表中（人工階段可用；自動階段由 _AUTO_BARE_EXCLUDED 排除）
    for lang in ("ko", "ja", "en"):
        assert lang in preferred_langs_for(lang), f"{lang} 的裸碼應保留（人工階段可用）"

    # de / fr / nl 保留裸碼後備（實測部分可用）
    for lang in ("de", "fr", "nl"):
        assert lang in preferred_langs_for(lang), f"{lang} 的裸碼應保留為後備"

    # 區碼變體與 -orig 區碼變體都有列
    assert "ko-KR-orig" in preferred_langs_for("ko")
    assert "ja-JP-orig" in preferred_langs_for("ja")
    assert "de-DE" in preferred_langs_for("de")


def test_preferred_langs_for_unknown_raises():
    """守 MUTATE: unknown_lang_no_raise。未知語言必須 ValueError。"""
    import pytest
    from youtube_summary.vtt import preferred_langs_for

    with pytest.raises(ValueError, match="未知來源語言"):
        preferred_langs_for("xx")


# ── 工單 11 修復包：守區碼軌（bug 2）─────────────────────────────


def test_pick_source_explicit_ko_matches_region_track():
    """守：source_lang=ko 在只有 ko-KR-orig 時要選到它。

    YouTube 真實字幕軌多為 ko-KR（不是裸 ko）。只列裸碼會選不到而退回 whisper，
    白白花時間下載音訊 + GPU 轉錄，等於明確模式失效。
    """
    from youtube_summary.vtt import pick_source

    r = pick_source({"subtitles": {"ko-KR-orig": [{"ext": "vtt"}]}}, "ko")
    assert r["kind"] == "manual", f"ko-KR-orig 應被選中，得到 {r}"
    assert r["lang"] == "ko-KR-orig"


def test_pick_source_explicit_ja_matches_region_track():
    """守：source_lang=ja 在只有 ja-JP-orig 時要選到它。"""
    from youtube_summary.vtt import pick_source

    r = pick_source({"automatic_captions": {"ja-JP-orig": [{"ext": "vtt"}]}}, "ja")
    assert r["kind"] == "auto", f"ja-JP-orig 應被選中，得到 {r}"
    assert r["lang"] == "ja-JP-orig"


def test_preferred_langs_for_accepts_list():
    """守：preferred_langs_for 接受 list（使用者 2026-12-07 裁定 C）。"""
    from youtube_summary.vtt import preferred_langs_for

    merged = preferred_langs_for(["ko", "en"])
    assert merged[0] == "ko-orig", "清單順序必須保留（第一個語言優先）"
    assert "ko-KR-orig" in merged
    assert "en-US-orig" in merged
    # 去重：en-orig 不得出現兩次
    assert merged.count("en-orig") == 1
    # ko/en 的裸碼保留在表中（人工階段可用），合併結果應含它們
    assert "ko" in merged and "en" in merged


def test_orig_track_preferred_over_bare_lang():
    """同一個軌類內同時有 de 與 de-orig 時，必須選 de-orig。

    2026-12-07 實測 6 語言 × 1-3 支影片（下載 URL 驗證）：
        de   裸碼 1/3 可用    -orig 3/3 可用
    裸碼的 URL 常回 HLS 播放清單（#EXTM3U）或 HTML 錯誤頁，不是 VTT 字幕。

    同一個軌類內同時有 de 與 de-orig 時，必須選 de-orig。
    用 de 而不是 ko：ko 的裸碼保留在表中，但 ko-orig 排在前面，兩者不會同時被選中，因此要用 de 才能測到排序。
    """
    from youtube_summary.vtt import pick_source

    # 自動字幕：de 與 de-orig 同時存在
    meta = {"automatic_captions": {"de": [{"ext": "vtt"}], "de-orig": [{"ext": "vtt"}]}}
    r = pick_source(meta, "de")
    assert r["lang"] == "de-orig", f"同時存在時必須選 -orig，得到 {r}"
    assert r["kind"] == "auto"

    # 人工字幕：de 與 de-orig 同時存在（同一軌類內也要 -orig 優先）
    meta2 = {"subtitles": {"de": [{"ext": "vtt"}], "de-orig": [{"ext": "vtt"}]}}
    r2 = pick_source(meta2, "de")
    assert r2["lang"] == "de-orig", f"人工軌類內也要 -orig 優先，得到 {r2}"
    assert r2["kind"] == "manual"


def test_bare_ko_falls_back_to_whisper_not_broken_track():
    """守：自動階段排除 ko 裸碼，只有自動裸碼時退 whisper（不選壞軌）。

    自動階段排除 ko 裸碼（實測 0/3 不可用：URL 回 HLS 播放清單或 HTML 錯誤頁，
    parse_vtt 得 0 段）。沒有 -orig 時要退 whisper，不可選到壞軌硬失敗。
    """
    from youtube_summary.vtt import pick_source

    meta = {"automatic_captions": {"ko": [{"ext": "vtt"}]}}
    r = pick_source(meta, "ko")
    assert r["kind"] == "whisper", f"ko 裸碼不可用，應退 whisper，得到 {r}"
    assert r["lang"] == ""


def test_bare_de_still_used_when_orig_missing():
    """守：de 裸碼保留為後備，沒有 -orig 時仍可用。

    de 實測 1/3 可用，保留裸碼後備；沒有 -orig 時仍要能用裸碼，
    否則所有 de 影片都會無謂地走 whisper。
    """
    from youtube_summary.vtt import pick_source

    meta = {"automatic_captions": {"de": [{"ext": "vtt"}]}}
    r = pick_source(meta, "de")
    assert r["kind"] == "auto", f"de 裸碼應可用，得到 {r}"
    assert r["lang"] == "de"


def test_preferred_langs_for_empty_list_raises():
    """守：preferred_langs_for 對空清單拋 ValueError（不靜默回空）。"""
    import pytest
    from youtube_summary.vtt import preferred_langs_for

    with pytest.raises(ValueError):
        preferred_langs_for([])


def test_pick_source_accepts_list_source_lang():
    """守：pick_source 的 source_lang 接受 list，不拋 TypeError。"""
    from youtube_summary.vtt import pick_source

    r = pick_source({"subtitles": {"en-US-orig": [{"ext": "vtt"}]}}, ["ko", "en"])
    assert r["kind"] == "manual", f"清單模式應選到 en-US-orig，得到 {r}"
    assert r["lang"] == "en-US-orig"


# ── 工單 11 修復包：守 reason 訊息（bug 1）──────────────────────


def test_explicit_reason_interpolates_lang():
    """守 MUTATE: reason_no_f_prefix。reason 必須展開 {lang}，不能是字面。"""
    from youtube_summary.vtt import pick_source

    r = pick_source({"subtitles": {"ko-orig": [{"ext": "vtt"}]}}, "ko")
    assert "{lang}" not in r["reason"], f"reason 沒有展開：{r['reason']!r}"
    assert "ko-orig" in r["reason"], f"reason 應含實際語言：{r['reason']!r}"

    r2 = pick_source({"automatic_captions": {"ko-orig": [{"ext": "vtt"}]}}, "ko")
    assert "{lang}" not in r2["reason"], f"reason 沒有展開：{r2['reason']!r}"


def test_pick_source_explicit_ko_does_not_fallback_to_en():
    """守 MUTATE: strict_no_fallback_en。

    這是工單的核心目的：指定 ko 時，有 en 字幕也不能拿（round3 問題 3）。
    """
    from youtube_summary.vtt import pick_source

    meta = {"subtitles": {"en": [{}]}}
    r = pick_source(meta, source_lang="ko")
    assert r["kind"] == "whisper", f"不該退回 en 字幕，實際 {r}"
    assert r["lang"] == ""


def test_pick_source_explicit_ko_finds_ko_orig():
    """守 MUTATE: explicit_ignores_own_lang。指定 ko 且有 ko 字幕時要拿。

    ko 的自動裸碼實測不可用，pick_source 在自動階段排除它，實際可用的是 ko-orig。
    """
    from youtube_summary.vtt import pick_source

    meta = {"subtitles": {"ko-orig": [{}], "en": [{}]}}
    r = pick_source(meta, source_lang="ko")
    assert r["kind"] == "manual"
    assert r["lang"] == "ko-orig"


def test_pick_source_explicit_zh_prefers_zh_tw():
    """守 MUTATE: zh_order_wrong。指定 zh 時優先 zh-TW。"""
    from youtube_summary.vtt import pick_source

    meta = {"subtitles": {"zh-Hans": [{}], "zh-TW": [{}]}}
    r = pick_source(meta, source_lang="zh")
    assert r["lang"] == "zh-TW"


def test_pick_source_explicit_falls_to_auto_captions():
    """守 MUTATE: explicit_skips_auto。manual 沒有但 auto 有時要拿 auto。

    自動階段排除 ko 裸碼，改用 ko-orig（實測可用的形式）。
    """
    from youtube_summary.vtt import pick_source

    meta = {"automatic_captions": {"ko-orig": [{}]}}
    r = pick_source(meta, source_lang="ko")
    assert r["kind"] == "auto"
    assert r["lang"] == "ko-orig"


def test_pick_source_explicit_unknown_lang_raises():
    """守 MUTATE: unknown_no_raise。source_lang="xx" 要 ValueError。"""
    import pytest
    from youtube_summary.vtt import pick_source

    with pytest.raises(ValueError, match="未知來源語言"):
        pick_source({"subtitles": {}}, source_lang="xx")


def test_pick_source_auto_unchanged_zh():
    """守 MUTATE: auto_unchanged。auto 模式的 zh 行為不變。"""
    from youtube_summary.vtt import pick_source

    assert pick_source({"subtitles": {"zh-TW": [{}]}})["lang"] == "zh-TW"


def test_pick_source_auto_unchanged_en_fallback():
    """守 MUTATE: auto_unchanged。auto 模式仍會在只有 en 時拿 en。"""
    from youtube_summary.vtt import pick_source

    r = pick_source({"subtitles": {"en": [{}]}})
    assert r["kind"] == "manual"
    assert r["lang"] == "en"


def test_pick_source_signature_has_no_prefer():
    """守 MUTATE: prefer_not_removed。prefer 參數必須消失。"""
    import inspect
    from youtube_summary.vtt import pick_source

    params = inspect.signature(pick_source).parameters
    assert "prefer" not in params, f"prefer 仍在簽章：{list(params)}"
    assert "source_lang" in params


def test_manual_bare_ko_beats_auto_orig():
    """守：人工軌的裸碼優先於自動軌的 -orig（明確模式人工階段可用裸碼）。"""
    from youtube_summary.vtt import pick_source

    meta = {
        "subtitles": {"ko": [{"ext": "vtt"}]},
        "automatic_captions": {"ko-orig": [{"ext": "vtt"}]},
    }
    r = pick_source(meta, "ko")
    assert r["kind"] == "manual", f"人工裸碼 ko 應優先於自動 -orig，得到 {r}"
    assert r["lang"] == "ko"


def test_manual_bare_en_is_reachable():
    """守：明確模式人工階段可選到 en 裸碼（裁定 A 恢復）。"""
    from youtube_summary.vtt import pick_source

    meta = {"subtitles": {"en": [{"ext": "vtt"}]}, "automatic_captions": {}}
    r = pick_source(meta, "en")
    assert r["kind"] == "manual", f"人工 en 裸碼應被選中，得到 {r}"
    assert r["lang"] == "en"


def test_manual_region_ja_jp_is_reachable():
    """守：明確模式人工階段可選到 ja-JP 區碼（裁定 A 恢復）。"""
    from youtube_summary.vtt import pick_source

    meta = {"subtitles": {"ja-JP": [{"ext": "vtt"}]}, "automatic_captions": {}}
    r = pick_source(meta, "ja")
    assert r["kind"] == "manual", f"人工 ja-JP 應被選中，得到 {r}"
    assert r["lang"] == "ja-JP"


def test_auto_bare_en_excluded_falls_to_whisper():
    """守：自動階段排除 en 裸碼（實測 URL 不可用），只有自動裸碼時退 whisper。"""
    from youtube_summary.vtt import pick_source

    meta = {"subtitles": {}, "automatic_captions": {"en": [{"ext": "vtt"}]}}
    r = pick_source(meta, "en")
    assert r["kind"] == "whisper", f"自動 en 裸碼應被排除，得到 {r}"
    assert r["lang"] == ""
