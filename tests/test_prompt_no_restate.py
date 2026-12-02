"""摘要 prompt 必須禁止模型複述逐字稿。

實測：模型會在 200 秒內一直複述 prompt + 分析，還沒開始寫摘要就超過
timeout。加上「直接從 { 開始」這條後，模型跳過自我複述。

守的突變：拿掉「直接從 { 開始」→ test_prompt_demands_direct_json 紅。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from youtube_summary.summarize import _build_chapter_prompt  # noqa: E402


def _chapter():
    return {
        "index": 0, "title": "T", "start": 0.0, "end": 60.0,
        "text": "[0.0] 測試",
        "text_timed": "[00:00:00] 測試",
    }


def test_prompt_demands_direct_json():
    p = _build_chapter_prompt(_chapter(), "zh-TW")
    assert "直接從 { 開始" in p


def test_prompt_forbids_restating_transcript():
    p = _build_chapter_prompt(_chapter(), "zh-TW")
    assert "不要複述逐字稿" in p
    assert "不要解釋你的分析過程" in p
