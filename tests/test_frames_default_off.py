"""預設不抽幀：視覺流程會跟摘要搶模型，導致摘要逾時。

2026-12-02 實測：14.8 分鐘影片跑 26 分鐘後，某章摘要逾時。
原因是沒帶 --no-frames，於是走視覺流程 → 呼叫 Gemma 描述 100 張圖，
同時摘要呼叫 Nemotron 排隊等，兩者搶同一台機器。

使用者決策：截圖不再是預設需求。要圖時明確加 `--frames`。

守的突變：
  - 預設值改回 False（預設抽幀）→ test_frames_is_off_by_default 紅
  - 移除 --frames 旗標 → test_frames_flag_enables 紅
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from youtube_summary.cli import build_parser  # noqa: E402


def test_frames_is_off_by_default():
    """不帶任何旗標時，no_frames 應為 True（表示不抽幀）。"""
    p = build_parser()
    args = p.parse_args(["https://youtu.be/xxx"])
    assert getattr(args, "no_frames") is True, (
        "預設應該不抽幀，實際 no_frames=False"
    )


def test_frames_flag_enables():
    """加 --frames 才會抽幀。"""
    p = build_parser()
    args = p.parse_args(["https://youtu.be/xxx", "--frames"])
    assert getattr(args, "no_frames") is False, "--frames 沒生效"
