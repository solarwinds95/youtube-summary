"""整合測試：摘要標的視覺重點必須真的傳到抽幀。

這是單元測試的盲點：plan_frames_from_points 自己測得再好，如果呼叫端
傳進沒有 visual_points 的章節，整條鏈就退回均勻取點。

守的突變：把 summarize_all 的結果換回原始的 chapters → 這裡必紅。
"""
from pathlib import Path

import youtube_summary.cli as cli


def _meta():
    return {"id": "vid1", "title": "T", "duration": 120.0, "lang": "zh-Hant"}


def _chapters_without_points():
    """模擬 split_chapters 的輸出：有 text，沒有 visual_points。"""
    return [
        {"index": 0, "title": "ch0", "start": 0.0, "end": 60.0,
         "text": "a", "text_timed": "[00:00:00] a", "zh": "摘要0"},
        {"index": 1, "title": "ch1", "start": 60.0, "end": 120.0,
         "text": "b", "text_timed": "[00:01:00] b", "zh": "摘要1"},
    ]


def test_extract_uses_visual_points_from_summary(tmp_path, monkeypatch):
    """_extract_and_describe 要收到「帶 visual_points 的章節」。

    這裡直接呼叫 _extract_and_describe，傳入已摘要的章節，斷言抽幀時間點
    等於 visual_points 的秒數，而不是均勻分布的結果。
    """
    chapters = _chapters_without_points()
    chapters[0]["visual_points"] = [(12.0, "第一個重點"), (30.0, "第二個重點")]
    chapters[1]["visual_points"] = [(75.0, "第三個重點")]

    captured: list[list[float]] = []

    def fake_extract(video_path, ts, out_dir, root=None):
        captured.append(list(ts))
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        return [d / f"f_{t}.jpg" for t in ts]

    monkeypatch.setattr(cli, "extract_frames", fake_extract)
    monkeypatch.setattr(cli, "fetch_video", lambda url, d: Path("/fake.mp4"))
    monkeypatch.setattr(cli, "_opt", lambda opts, k, d=None: {
        "no_frames": False, "no_describe": True,
    }.get(k, d))

    frames, descs = cli._extract_and_describe(
        "https://youtu.be/vid1", {}, chapters, _meta(), tmp_path)

    assert captured == [[12.0, 30.0], [75.0]], (
        f"抽幀時間點不是 visual_points 給的：{captured}")
    assert len(frames[0]) == 2 and len(frames[1]) == 1
