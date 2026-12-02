"""`text_timed` 不能產生雙層時間戳。

實測發現：whisper 轉錄的片段本身帶 `[0.0]` 前綴，`_timed_text` 又加上
`[00:00:00]`，變成 `[00:00:00] [0.0] ...`。模型看到兩層時間戳會先複述
整份逐字稿再開始分析，單章跑到 200 秒以上還沒進摘要。

守的突變：
  - 拿掉既有時間戳剝除 → test_strips_existing_prefix 紅
  - 連字幕的 `[00:00:12.616]` 形式也沒剝 → test_strips_vtt_inline_timestamp 紅
  - 把正常內容吃掉 → test_preserves_normal_text 紅
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from youtube_summary.chapters import _timed_text  # noqa: E402


def test_strips_existing_prefix():
    """`[0.0]` 這種秒數前綴要被剝掉，只留一層 hh:mm:ss。"""
    segs = [{"start": 0.0, "end": 5.0, "text": "[0.0] 不過幾天前還跌到一年新低"}]
    out = _timed_text(segs)
    assert out == "[00:00:00] 不過幾天前還跌到一年新低", repr(out)
    assert out.count("[") == 1


def test_strips_vtt_inline_timestamp():
    """VTT 的行內時間戳 `<00:00:12.616>` 或 `[00:00:12.616]` 也要剝。"""
    segs = [{"start": 12.6, "end": 15.0, "text": "[00:00:12.616] 昨天單日暴漲"}]
    out = _timed_text(segs)
    assert out == "[00:00:12] 昨天單日暴漲", repr(out)


def test_preserves_normal_text():
    """沒有前綴的內容要原樣保留，不能誤刪中括號外的字。"""
    segs = [
        {"start": 0.0, "end": 2.0, "text": "大家好"},
        {"start": 2.0, "end": 4.0, "text": "今天談 AI"},
    ]
    out = _timed_text(segs)
    assert out == "[00:00:00] 大家好[00:00:02] 今天談 AI", repr(out)


def test_keeps_brackets_inside_content():
    """內容中間的中括號不是時間戳，不能動。"""
    segs = [{"start": 5.0, "end": 9.0, "text": "[示意圖] 這張圖說明成長"}]
    out = _timed_text(segs)
    assert out == "[00:00:05] [示意圖] 這張圖說明成長", repr(out)
