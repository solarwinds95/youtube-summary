"""Seam 1 的失敗測試：章節要帶時間軸給摘要 LLM 看。

守的突變：
  - text_timed 與 text 相同（忘了加時間戳）→ 這裡看不到 [hh:mm:ss]
  - 時間格式錯誤（缺秒、用分號）→ 正則對不上
  - text 被污染成帶時間戳 → test_chapter_text_stays_clean 紅
"""
import re

import youtube_summary.chapters as ch


def _transcript():
    return [
        {"start": 0.0, "end": 2.5, "text": "大家好"},
        {"start": 2.5, "end": 5.0, "text": "今天談 AI"},
        {"start": 5.0, "end": 9.0, "text": "先講第一件事"},
        {"start": 9.0, "end": 14.0, "text": "第二件事"},
        {"start": 14.0, "end": 20.0, "text": "最後總結"},
    ]


def _meta():
    return {
        "id": "abc",
        "title": "測試影片",
        "duration": 20.0,
        "chapters": [
            {"title": "開場", "start_time": 0.0, "end_time": 5.0},
            {"title": "重點", "start_time": 5.0},
        ],
    }


def test_chapter_has_timed_text():
    """每個章節都要有 text_timed，且每句前面帶 [hh:mm:ss]。"""
    chapters = ch._convert_official(_meta()["chapters"], _transcript())

    for c in chapters:
        assert "text_timed" in c, f"章節缺少 text_timed：{c.get('title')}"
        assert c["text_timed"], f"text_timed 是空的：{c.get('title')}"

    timed = chapters[1]["text_timed"]
    stamps = re.findall(r"\[(\d{2}:\d{2}:\d{2})\]", timed)
    assert stamps, f"text_timed 裡找不到 [hh:mm:ss]：{timed!r}"
    assert stamps == ["00:00:05", "00:00:09", "00:00:14"], f"時間戳序列不符：{stamps}"


def test_timed_text_covers_every_sentence():
    """逐句都要有自己的時間戳，不是整章只有一個。

    既有設計會讓第一個官方章節從「中點」開始（避免第一章吃掉影片開頭
    沒有章節標記的那段），所以章節一只有一句。用章節二驗多句。
    """
    chapters = ch._convert_official(_meta()["chapters"], _transcript())
    timed = chapters[1]["text_timed"]
    stamps = re.findall(r"\[\d{2}:\d{2}:\d{2}\]", timed)
    assert len(stamps) == 3, f"章節二應有 3 個時間戳，實際 {len(stamps)}：{timed!r}"


def test_chapter_text_stays_clean():
    """text 不能有時間戳 —— renderer 與舊呼叫端靠它保持乾淨。"""
    chapters = ch._convert_official(_meta()["chapters"], _transcript())
    for c in chapters:
        assert "[" not in c["text"], f"text 被時間戳污染：{c['text']!r}"
        assert "00:" not in c["text"]


def test_timed_text_preserves_sentence_content():
    """加時間戳不等於改內容：把時間戳拿掉後，剩下的字要跟 text 一致。"""
    chapters = ch._convert_official(_meta()["chapters"], _transcript())
    for c in chapters:
        stripped = re.sub(r"\[\d{2}:\d{2}:\d{2}\]\s*", "", c["text_timed"])
        assert stripped == c["text"], (
            f"去掉時間戳後與 text 不同：\n  stripped={stripped!r}\n  text={c['text']!r}"
        )
