"""Seam 2 的失敗測試：摘要要同時產出視覺重點（時間 + 說明）。

守的突變：
  - prompt 沒用 text_timed（LLM 看不到時間）→ 這條抓不到，但
    test_prompt_uses_timed_text 會紅
  - 解析器把非法時間收進來（超出章節範圍）→ test_drops_out_of_range
  - 張數上限沒作用 → test_caps_at_eight
  - 說明空白仍收 → test_drops_empty_note
"""
import json

import pytest

import youtube_summary.summarize as sm


def _chapter(**kw):
    base = {
        "index": 0,
        "title": "開場",
        "start": 10.0,
        "end": 40.0,
        "text": "大家好今天談AI",
        "text_timed": "[00:00:10] 大家好[00:00:12] 今天談AI",
    }
    base.update(kw)
    return base


def test_prompt_uses_timed_text():
    """摘要 prompt 必須餵 text_timed，否則 LLM 無法標時間。"""
    prompt = sm._build_chapter_prompt(_chapter(), "zh-TW")
    assert "[00:00:10]" in prompt, f"prompt 裡沒有時間戳：{prompt[:300]}"
    assert "大家好今天談AI" not in prompt, "prompt 仍在用沒有時間軸的 text"


def test_prompt_requests_visual_points():
    """prompt 要明確要求輸出視覺重點與時間。"""
    prompt = sm._build_chapter_prompt(_chapter(), "zh-TW")
    assert "visual_points" in prompt, "prompt 沒有要求 visual_points"


def test_parses_valid_visual_points():
    """合法 JSON → 取回 (時間秒數, 說明) 清單。"""
    raw = json.dumps({
        "summary": "這章講了 AI 監管。",
        "visual_points": [
            {"t": "00:00:12", "note": "Dario 在 X 發文"},
            {"t": "00:00:25", "note": "兩個時鐘的比喻"},
        ],
    }, ensure_ascii=False)
    summary, points = sm._parse_summary_json(raw, chapter_start=10.0, chapter_end=40.0)
    assert summary == "這章講了 AI 監管。"
    assert points == [(12.0, "Dario 在 X 發文"), (25.0, "兩個時鐘的比喻")]


def test_parses_fenced_json():
    """LLM 常包 ```json 圍欄；要能剝掉。"""
    raw = '```json\n{"summary": "摘要", "visual_points": [{"t": "00:00:15", "note": "圖一"}]}\n```'
    summary, points = sm._parse_summary_json(raw, chapter_start=10.0, chapter_end=40.0)
    assert summary == "摘要"
    assert points == [(15.0, "圖一")]


def test_drops_out_of_range_points():
    """超出章節範圍的時間點要丟掉 —— 抽幀會取到別的章或影片外的畫面。"""
    raw = json.dumps({
        "summary": "摘要",
        "visual_points": [
            {"t": "00:00:05", "note": "太早"},
            {"t": "00:00:20", "note": "剛好"},
            {"t": "00:01:00", "note": "太晚"},
        ],
    }, ensure_ascii=False)
    _, points = sm._parse_summary_json(raw, chapter_start=10.0, chapter_end=40.0)
    assert points == [(20.0, "剛好")]


def test_drops_empty_note():
    """說明是空白的不要收 —— 那張圖沒有任何資訊價值。"""
    raw = json.dumps({
        "summary": "摘要",
        "visual_points": [
            {"t": "00:00:12", "note": ""},
            {"t": "00:00:20", "note": "   "},
            {"t": "00:00:25", "note": "有用的"},
        ],
    }, ensure_ascii=False)
    _, points = sm._parse_summary_json(raw, chapter_start=10.0, chapter_end=40.0)
    assert points == [(25.0, "有用的")]


def test_caps_at_eight():
    """最多 8 張，保護後續抽幀與 PDF 長度。"""
    pts = [{"t": f"00:00:{i + 11:02d}", "note": f"第{i}點"} for i in range(12)]
    raw = json.dumps({"summary": "摘要", "visual_points": pts}, ensure_ascii=False)
    _, points = sm._parse_summary_json(raw, chapter_start=10.0, chapter_end=40.0)
    assert len(points) == sm.MAX_VISUAL_POINTS


def test_bad_json_raises():
    """無法解析要拋錯，讓上層決定重試或退化。"""
    with pytest.raises(sm.SummaryError):
        sm._parse_summary_json("這不是 JSON", chapter_start=10.0, chapter_end=40.0)


def test_missing_summary_raises():
    """JSON 合法但沒有 summary 欄位 → 視為格式錯誤。"""
    raw = json.dumps({"visual_points": []}, ensure_ascii=False)
    with pytest.raises(sm.SummaryError):
        sm._parse_summary_json(raw, chapter_start=10.0, chapter_end=40.0)
