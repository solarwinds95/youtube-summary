"""畫面取樣與視覺描述測試（ticket 07）。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from youtube_summary.errors import LLMError
from youtube_summary.frames import (
    FrameError,
    _cue_timestamps,
    _dense_timestamps,
    _has_visual_cue,
    describe_chapter_frames,
    describe_frame,
    extract_frames,
    pick_timestamps,
)

# ── helpers ──────────────────────────────────────────────────────

def _chap(start: float, end: float) -> dict:
    return {"start": start, "end": end}

TRANSCRIPT_WITH_CUES = [
    {"start": 0.0, "end": 5.0, "text": "歡迎觀看"},
    {"start": 10.0, "end": 15.0, "text": "這張圖顯示營收成長"},
    {"start": 20.0, "end": 25.0, "text": "如圖所示，趨勢向上"},
    {"start": 30.0, "end": 35.0, "text": "沒有線索"},
]

TRANSCRIPT_NO_CUES = [
    {"start": 0.0, "end": 5.0, "text": "普通內容"},
    {"start": 10.0, "end": 15.0, "text": "更多內容"},
]

LONG_TEXT = "這是一段用於測試的章節文字，內容足夠長以確保超過五十個字元門檻，這段文字應該有六十個以上的中文字元來確保測試能正常進入預設分支或視覺線索分支而不是短文字密集取樣分支"


# ── _has_visual_cue ────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("這張圖很清楚", True),
    ("你看這裡可以看到趨勢", True),
    ("如圖所示，營收成長", True),
    ("畫面中顯示數據", True),
    ("這裡可以看到詳細資訊", True),
    ("look at this chart", True),
    ("as you can see from the graph", True),
    ("this chart shows revenue", True),
    ("this graph is clear", True),
    ("普通內容，無線索", False),
    ("", False),
])
def test_has_visual_cue(text, expected):
    assert _has_visual_cue(text) is expected


# ── pick_timestamps ────────────────────────────────────────────

def test_general_chapter_has_timestamp():
    """一般章節回傳 ≥ 1 個時間點。"""
    result = pick_timestamps(_chap(0, 60), "這是一段很長的一般章節內容，用來測試預設分支是否正常運作。這段文字應該超過五十個字元，確保 pick_timestamps 進入預設的中點取樣路徑，而不是視覺線索或短文字分支。")
    assert len(result) >= 1


def test_timestamp_not_start():
    """時間點不等於 start 本身。"""
    result = pick_timestamps(_chap(0, 60), LONG_TEXT)
    assert all(t != 0.0 for t in result)


def test_timestamps_within_chapter():
    """所有時間點都在章節範圍內。"""
    result = pick_timestamps(_chap(0, 2), "這張圖顯示數據。" + LONG_TEXT)
    assert all(0.0 <= t <= 2.0 for t in result)
    # 有視覺線索時應有 ≥ 2 個時間點（clamping 讓邊界值也被採樣進入範圍）
    assert len(result) >= 2


def test_visual_cue_adds_timestamps():
    """章節文字含視覺線索時回傳 ≥ 2 個時間點。"""
    result = pick_timestamps(_chap(0, 60), "這張圖顯示營收成長。" + LONG_TEXT)
    assert len(result) >= 2


def test_short_text_get_multiple_timestamps():
    """章節文字少於 50 字時回傳 ≥ 2 個時間點。"""
    result = pick_timestamps(_chap(0, 120), "短文")
    assert len(result) >= 2


def test_pick_timestamps_all_within_range():
    """視覺線索章節的時間點都在範圍內。"""
    result = pick_timestamps(_chap(5, 55), "如圖所示")
    assert all(5.0 <= t <= 55.0 for t in result)
    assert len(result) >= 2


def test_pick_timestamps_not_equal_start():
    """時間點不等於 start。"""
    result = pick_timestamps(_chap(10, 70), "這張圖")
    assert all(t != 10.0 for t in result)


# ── _cue_timestamps ────────────────────────────────────────────

def test_cue_timestamps_finds_visual_cues():
    """找出含視覺線索的段落時間。"""
    chapter = _chap(0, 40)
    result = _cue_timestamps(chapter, TRANSCRIPT_WITH_CUES)
    assert len(result) >= 1
    assert all(0.0 <= t <= 40.0 for t in result)


def test_cue_timestamps_no_cues_returns_empty():
    """無視覺線索時回傳空清單。"""
    chapter = _chap(0, 40)
    result = _cue_timestamps(chapter, TRANSCRIPT_NO_CUES)
    assert result == []


def test_cue_timestamps_max_three():
    """最多 3 個時間點。"""
    chapter = _chap(0, 100)
    many_cues = [
        {"start": float(i * 5), "end": float(i * 5 + 2), "text": "這張圖"}
        for i in range(20)
    ]
    result = _cue_timestamps(chapter, many_cues)
    assert len(result) <= 3


# ── _dense_timestamps ──────────────────────────────────────────

def test_dense_timestamps_within_range():
    """密集取樣的時間點都在章節範圍內。"""
    chapter = _chap(0, 100)
    result = _dense_timestamps(chapter)
    assert all(0.0 <= t <= 100.0 for t in result)


def test_dense_timestamps_not_start():
    """密集取樣不包含 start 本身。"""
    chapter = _chap(0, 100)
    result = _dense_timestamps(chapter)
    assert 0.0 not in result


def test_dense_timestamps_max_n():
    """最多 max_n 個時間點。"""
    chapter = _chap(0, 1000)
    result = _dense_timestamps(chapter, step=30, max_n=5)
    assert len(result) <= 5


def test_dense_timestamps_short_chapter():
    """短章節可能回傳空清單（由 pick_timestamps 補足）。"""
    chapter = _chap(0, 10)
    result = _dense_timestamps(chapter)
    # start+30 > end，所以沒有取樣點
    assert result == []


# ── extract_frames ─────────────────────────────────────────────

@pytest.fixture(scope="module")
def test_video(tmp_path_factory):
    """產一張測試影片供 extract_frames 使用。"""
    video_path = tmp_path_factory.mktemp("video") / "test.mp4"
    cmd = [
        "ffmpeg", "-f", "lavfi", "-i", "testsrc=duration=5:size=640x480",
        "-pix_fmt", "yuv420p", str(video_path), "-y",
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=120)
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    return video_path


def test_extract_frames_produces_jpg(test_video, tmp_path):
    """extract_frames 產出可開啟的 JPG。"""
    outdir = tmp_path / "frames"
    timestamps = [1.0, 2.0, 3.0]
    result = extract_frames(Path(test_video), timestamps, outdir)
    assert len(result) == 3
    for p in result:
        assert p.exists()
        assert p.suffix == ".jpg"


# ── describe_frame ─────────────────────────────────────────────

def test_extract_frames_hung_ffmpeg_returns_none(tmp_path, monkeypatch):
    """守 frames.py 的 ffmpeg timeout（安全-2）：卡住的那張回 None，不掛住 executor。

    真實的 subprocess.run 在 timeout 到期後會殺掉子行程並丟 TimeoutExpired；
    這裡用同一個例外模擬「ffmpeg 卡住」，不真的等 60 秒。
    若 subprocess.run 沒帶 timeout，假函式會拋 AssertionError（而不是掛住）。
    突變「拿掉 timeout=60」時本測試必須紅。
    """
    seen_timeouts = []

    def hung_ffmpeg(cmd, capture_output=False, timeout=None, **kwargs):
        seen_timeouts.append(timeout)
        if timeout is None:
            raise AssertionError("ffmpeg 沒有 timeout，卡住時會永遠掛住")
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(subprocess, "run", hung_ffmpeg)

    frames = extract_frames(tmp_path / "video.mp4", [1.0, 2.0], tmp_path / "out")

    assert frames == [None, None], f"卡住的張要回 None 並保留位置，實際 {frames}"
    assert seen_timeouts == [60, 60], f"每張 ffmpeg 都要帶 timeout=60，實際 {seen_timeouts}"


def test_describe_frame_with_mock(tmp_path):
    """注入假 llm_call，不發網路請求。"""
    image_path = tmp_path / "test.jpg"
    image_path.write_bytes(b"\xff\xd8\xff\xe0fake_jpeg")

    calls = []

    def fake_llm_call(img: Path) -> str:
        calls.append(img)
        return "這是一張測試圖片"

    result = describe_frame(image_path, llm_call=fake_llm_call)
    assert result == "這是一張測試圖片"
    assert len(calls) == 1
    assert calls[0] == image_path


def test_describe_frame_empty_raises(tmp_path):
    """llm_call 回空字串時拋 FrameError。"""
    image_path = tmp_path / "test.jpg"
    image_path.write_bytes(b"\xff\xd8\xff\xe0fake_jpeg")

    def fake_llm_call(img: Path) -> str:
        return ""

    with pytest.raises(FrameError):
        describe_frame(image_path, llm_call=fake_llm_call)


def test_describe_frame_none_result_raises(tmp_path):
    """llm_call 回 None 時拋 FrameError。"""
    image_path = tmp_path / "test.jpg"
    image_path.write_bytes(b"\xff\xd8\xff\xe0fake_jpeg")

    def fake_llm_call(img: Path) -> str | None:
        return None  # type: ignore[return-value]

    with pytest.raises(FrameError):
        describe_frame(image_path, llm_call=fake_llm_call)

def test_visual_cue_detected():
    """_has_visual_cue 能偵測出視覺線索。"""
    assert _has_visual_cue("這張圖很清楚") is True
    assert _has_visual_cue("look at this chart") is True



# ── 時長預算 ─────────────────────────────────

def test_frame_budget_short_video_is_dense():
    from youtube_summary.frames import frame_budget

    # 每 MIN_FRAME_GAP 秒一張：20 秒 → ceil(20 / 5) = 4
    assert frame_budget(20) == 4


def test_frame_budget_scales_with_duration():
    from youtube_summary.frames import frame_budget

    assert frame_budget(45) == 9   # ceil(45 / 5)
    assert frame_budget(120) == 24 # ceil(120 / 5)
    assert frame_budget(400) == 80 # ceil(400 / 5)


def test_frame_budget_caps_at_max():
    from youtube_summary.frames import frame_budget

    assert frame_budget(3600) == 100
    assert frame_budget(3600, max_frames=50) == 50


def test_frame_budget_handles_zero_and_negative():
    from youtube_summary.frames import frame_budget

    assert frame_budget(0) == 1
    assert frame_budget(-5) == 1


def test_frame_budget_is_monotonic():
    """影片越長，預算不能變少。"""
    from youtube_summary.frames import frame_budget

    prev = 0
    for d in (10, 30, 31, 60, 61, 180, 181, 600, 601, 3600):
        cur = frame_budget(d)
        assert cur >= prev, f"{d}s 預算 {cur} 小於前一個 {prev}"
        prev = cur


def test_frame_scale_caps_extreme_portrait(tmp_path):
    """9:21 極端豎屏要被截到 1998 高，不能讓寬度比例決定高度。"""
    import shutil
    import subprocess

    import pytest
    from PIL import Image

    from youtube_summary.frames import MAX_FRAME_HEIGHT, extract_frames

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg 不可用")

    video = tmp_path / "portrait.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-f", "lavfi", "-i", "testsrc=duration=2:size=1080x2520:rate=1",
             "-pix_fmt", "yuv420p", str(video), "-y"],
            capture_output=True, check=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")

    frames = extract_frames(video, [1.0], tmp_path / "out")
    assert frames and frames[0] is not None

    w, h = Image.open(frames[0]).size
    assert h <= MAX_FRAME_HEIGHT, f"高度 {h} 超過上限 {MAX_FRAME_HEIGHT}"
    assert w == 960, f"寬度應該 960，實際 {w}"


def test_frame_scale_does_not_upscale_small_video(tmp_path):
    """小於 960 寬的影片不該被放大。"""
    import shutil
    import subprocess

    import pytest
    from PIL import Image

    from youtube_summary.frames import extract_frames

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg 不可用")

    video = tmp_path / "small.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-f", "lavfi", "-i", "testsrc=duration=2:size=640x480:rate=1",
             "-pix_fmt", "yuv420p", str(video), "-y"],
            capture_output=True, check=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")

    frames = extract_frames(video, [1.0], tmp_path / "out2")
    w, h = Image.open(frames[0]).size
    assert w == 640, f"不該放大，實際 {w}"


# ── describe_chapter_frames：每章選 N 張，斷言「選了哪幾張」 ─────────

def _frames_named(n: int) -> list[Path]:
    return [Path(f"f{i}.jpg") for i in range(n)]


def _recording_llm(seen: list[str], fail_on: frozenset[str] = frozenset()):
    """假視覺模型：把被選中的檔名記進 seen；fail_on 內的檔名拋 FrameError。"""
    def call(img: Path) -> str:
        seen.append(img.name)
        if img.name in fail_on:
            raise FrameError("假裝這張失敗")
        return f"描述 {img.name}"
    return call


def test_describe_chapter_frames_n4_per3_picks_f0_f2_f3():
    """n=4、per=3 → 選 f0、f2、f3。int() 會選成 f0、f1、f3（前段擠在一起）。"""
    seen: list[str] = []
    describe_chapter_frames(_frames_named(4), per_chapter=3, llm_call=_recording_llm(seen))
    assert seen == ["f0.jpg", "f2.jpg", "f3.jpg"], f"選點錯（int() 會得 f1）：{seen}"


def test_describe_chapter_frames_n8_per4_picks_f0_f2_f5_f7():
    """n=8、per=4 → 選 f0、f2、f5、f7。int() 會選成 f0、f2、f4、f7。"""
    seen: list[str] = []
    describe_chapter_frames(_frames_named(8), per_chapter=4, llm_call=_recording_llm(seen))
    assert seen == ["f0.jpg", "f2.jpg", "f5.jpg", "f7.jpg"], f"選點錯（int() 會得 f4）：{seen}"


def test_describe_chapter_frames_per2_takes_head_and_tail():
    """per=2 必取頭尾：n=7 → f0、f6。"""
    seen: list[str] = []
    describe_chapter_frames(_frames_named(7), per_chapter=2, llm_call=_recording_llm(seen))
    assert seen == ["f0.jpg", "f6.jpg"], f"per=2 應取頭尾：{seen}"


def test_describe_chapter_frames_one_failure_is_skipped_not_raised():
    """單張 FrameError 跳過：f1 失敗 → 仍逐張嘗試，回 f0、f2 兩筆描述，不拋錯。"""
    seen: list[str] = []
    out = describe_chapter_frames(
        _frames_named(3), per_chapter=3,
        llm_call=_recording_llm(seen, fail_on=frozenset({"f1.jpg"})))
    assert seen == ["f0.jpg", "f1.jpg", "f2.jpg"], f"應逐張嘗試：{seen}"
    assert out == ["描述 f0.jpg", "描述 f2.jpg"], f"應只剩成功的兩筆：{out}"


def test_describe_chapter_frames_empty_returns_empty():
    seen: list[str] = []
    assert describe_chapter_frames([], per_chapter=3, llm_call=_recording_llm(seen)) == []
    assert seen == [], "空清單不該呼叫視覺模型"


def test_describe_chapter_frames_llm_error_is_not_swallowed():
    """LLMError（不合規端點）是拒絕，不是單張失敗：必須中止，不能當成跳過。"""
    def refuse(img: Path) -> str:
        raise LLMError("端點不合規")

    with pytest.raises(LLMError):
        describe_chapter_frames(_frames_named(3), per_chapter=3, llm_call=refuse)
