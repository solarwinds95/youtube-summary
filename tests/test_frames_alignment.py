"""frames 位置對應：一張失敗不能讓全部都沒圖，也不能錯位。"""

from pathlib import Path

import youtube_summary.frames as F
from youtube_summary.render_md import render_markdown
from youtube_summary.render_html import render_html


def _chapter(i, title):
    return {
        "title": title,
        "start": float(i * 20),
        "end": float((i + 1) * 20),
        "zh": f"第{i+1}章摘要",
        "en": None,
        "lang": "zh-TW",
    }


def _meta():
    return {"id": "abc12345678", "title": "T", "duration": 60, "channel": "c"}


def _summary(chapters):
    return {"overall": "總結", "chapters": chapters}


def test_extract_frames_preserves_none_positions():
    """失敗的位置要留 None，不能壓縮。"""
    import subprocess
    import tempfile
    from unittest.mock import patch

    real_run = subprocess.run

    def fake_run(cmd, **kw):
        # 只有 frame_20.0.jpg 失敗
        target = Path(cmd[-2])
        if "20.0" in target.name:
            return subprocess.CompletedProcess(cmd, 1, b"", b"boom")
        target.write_bytes(b"jpg")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    with patch.object(subprocess, "run", side_effect=fake_run):
        with tempfile.TemporaryDirectory() as td:
            out = F.extract_frames(Path("x.mp4"), [0.0, 20.0, 40.0], Path(td))
            assert len(out) == 3, f"應該保留 3 個位置，實際 {len(out)}"
            assert out[0] is not None
            assert out[1] is None, "第二張失敗應該留 None"
            assert out[2] is not None


def test_render_md_embeds_per_chapter_despite_gap(tmp_path):
    """第 2 章無圖，第 1、3 章仍要有圖且不錯位。"""
    chapters = [_chapter(0, "A"), _chapter(1, "B"), _chapter(2, "C")]
    frames = [tmp_path / "f1.jpg", None, tmp_path / "f3.jpg"]
    frames[0].write_bytes(b"fake")
    frames[2].write_bytes(b"fake")

    out = render_markdown(_summary(chapters), _meta(), frames=frames, outdir=tmp_path)
    md = out.read_text(encoding="utf-8")

    assert "frames/f1.jpg" in md, "第 1 章應該有圖"
    assert "frames/f3.jpg" in md, "第 3 章應該有圖"
    assert "![B](" not in md, "第 2 章不該有圖"


def test_render_md_no_images_when_all_none(tmp_path):
    chapters = [_chapter(0, "A"), _chapter(1, "B")]
    out = render_markdown(
        _summary(chapters), _meta(), frames=[None, None], outdir=tmp_path
    )
    assert "![" not in out.read_text(encoding="utf-8")


def test_render_html_embeds_per_chapter_despite_gap(tmp_path):
    chapters = [_chapter(0, "A"), _chapter(1, "B"), _chapter(2, "C")]
    frames = [tmp_path / "f1.jpg", None, tmp_path / "f3.jpg"]
    frames[0].write_bytes(b"fake")
    frames[2].write_bytes(b"fake")

    out = render_html(_summary(chapters), _meta(), frames=frames, outdir=tmp_path)
    html = out.read_text(encoding="utf-8")

    assert "f1.jpg" in html
    assert "f3.jpg" in html
    assert html.count("<img") == 2, f"應該 2 張圖，實際 {html.count('<img')}"
