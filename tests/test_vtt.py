"""VTT parsing and source selection tests."""

from __future__ import annotations

import json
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
    """NOTE 區塊不出現在結果裡。"""
    text = _read_fixture("auto_en.vtt")
    result = parse_vtt(text)
    note_phrases = [c["text"] for c in result if "comment" in c["text"].lower() or "block" in c["text"].lower()]
    assert len(note_phrases) == 0, f"NOTE 區塊未被過濾: {note_phrases}"


def test_parse_vtt_c_brackets_removed(tmp_path) -> None:
    """<c> 標籤被清除，結果文字中無 < 字元。"""
    text = _read_fixture("auto_en.vtt")
    result = parse_vtt(text)
    for cue in result:
        assert "<" not in cue["text"], f"<c> 未被清除: {cue['text']!r}"


def test_parse_vtt_time_stamp_removed(tmp_path) -> None:
    """時間戳記 <00:00:12.616> 被清除。"""
    text = _read_fixture("auto_en.vtt")
    result = parse_vtt(text)
    for cue in result:
        assert "<" not in cue["text"], f"<00:...> 時間戳記未被清除: {cue['text']!r}"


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


def test_pick_source_description_longer_than_200(tmp_path) -> None:
    """只有 description > 200 字元 → kind == 'description'."""
    meta = {
        "subtitles": {},
        "automatic_captions": {},
        "description": "A" * 250,
    }
    result = pick_source(meta)
    assert result["kind"] == "description"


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


def test_to_taiwan_tw_keeps_as_is(tmp_path) -> None:
    """to_taiwan('項目', 'zh-TW') == '項目'（不轉換）。"""
    result = to_taiwan("項目", "zh-TW")
    assert result == "項目"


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


def test_to_taiwan_zh_tw_bypasses_opencc(monkeypatch) -> None:
    """zh-TW 不得呼叫 opencc（已是台灣用詞）。"""
    import youtube_summary.vtt as m

    def fake(*a, **k):
        raise AssertionError("zh-TW 不該呼叫 opencc")

    monkeypatch.setattr(m, "_to_taiwan_opencc", fake)
    assert to_taiwan("專案與軟體", "zh-TW") == "專案與軟體"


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
    import subprocess as sp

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
