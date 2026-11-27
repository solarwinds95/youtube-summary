"""畫面取樣與視覺描述（ticket 07）。"""

from __future__ import annotations

import base64
import json
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import llm


VISUAL_CUES = [
    "這張圖", "你看這裡", "如圖", "畫面", "這裡可以看到",
    "look at this", "as you can see", "this chart", "this graph",
]

# 圖片高度上限：某些視覺模型的輸入限制在 1998px。豎屏影片縮到 960 寬後
# 高度可能超限，因此獨立設一個上限，不讓寬度比例決定高度。
MAX_FRAME_HEIGHT = 1998

from .errors import FrameError
# ── 取樣策略 ──────────────────────────────────────────────────────

def _has_visual_cue(text: str) -> bool:
    """偵測文字是否包含指涉畫面的關鍵詞。"""
    text_lower = text.lower()
    return any(cue.lower() in text_lower for cue in VISUAL_CUES)


def _dense_timestamps(chapter: dict, step: float = 30.0, max_n: int = 5) -> list[float]:
    """文字稀疏時的密集取樣：每 step 秒一幀，最多 max_n 幀。"""
    start = float(chapter["start"])
    end = float(chapter["end"])

    ts: list[float] = []
    t = start + step  # 不取 start 本身（常是轉場黑畫面）
    while t <= end and len(ts) < max_n:
        ts.append(round(t, 6))
        t += step

    return sorted(set(ts))


def _cue_timestamps(chapter: dict, transcript: list[dict]) -> list[float]:
    """找出指涉畫面的段落時間，±3 秒加密取樣，最多 3 幀/章。"""
    start = float(chapter["start"])
    end = float(chapter["end"])

    ts: list[float] = []
    for seg in transcript:
        seg_text = str(seg.get("text", ""))
        if not _has_visual_cue(seg_text):
            continue
        seg_start = float(seg["start"])
        for t in (seg_start - 3.0, seg_start, seg_start + 3.0):
            t = max(start, min(t, end))
            if start <= t <= end and round(t, 6) not in ts:
                ts.append(round(t, 6))

    return sorted(ts)[:3]


def frame_budget(duration_sec: float, max_frames: int = 100) -> int:
    """依影片長度決定總抽幀預算。

    短影片密度高（每一兩秒就有畫面），長影片稀疏但總數更多。
    固定「每章 N 張」在 60 分鐘的影片上只能拿到 12 張，覆蓋不足；
    反之在 20 秒的短片上也浪費。
    """
    if duration_sec <= 0:
        return 1
    if duration_sec <= 30:
        return min(max_frames, max(12, int(round(duration_sec))))
    if duration_sec <= 60:
        return min(max_frames, 40)
    if duration_sec <= 180:
        return min(max_frames, 60)
    if duration_sec <= 600:
        return min(max_frames, 80)
    return max_frames


def pick_timestamps(chapter: dict, chapter_text: str) -> list[float]:
    """決定該章要抽哪些時間點。回傳清單內所有值皆在 [start, end] 內，且不等於 start。"""
    start = float(chapter["start"])
    end = float(chapter["end"])

    # 文字指涉畫面：±3 秒加密取樣，最多 3 幀/章
    if _has_visual_cue(chapter_text):
        candidates = [start + 3.0, (start + end) / 2.0, end - 3.0]
        ts: list[float] = []
        for p in candidates:
            t = max(start, min(p, end))
            if start < t <= end and round(t, 6) not in ts:
                ts.append(round(t, 6))
        # 保證至少 2 個時間點（驗收要求：含視覺線索時 ≥ 2）
        if len(ts) < 2:
            mid = (start + end) / 2.0
            if start < mid <= end and round(mid, 6) not in ts:
                ts.append(round(mid, 6))
        return sorted(ts)[:3]

    # 文字少於 50 字：每 30 秒一幀，最多 5 幀/章
    if len(chapter_text.strip()) < 50:
        ts = _dense_timestamps(chapter)
        # 補足至少 2 個時間點
        if len(ts) < 2:
            mid = (start + end) / 2.0
            if start < mid <= end and round(mid, 6) not in ts:
                ts.append(round(mid, 6))
        return sorted(ts)[:3]

    # 預設：章節中點（不是 start）
    mid = (start + end) / 2.0
    if start < mid <= end:
        return [round(mid, 6)]
    # 極端情況 fallback
    t = start + (end - start) * 0.5 if end > start else end
    return [round(t, 6)] if start < t <= end else []


# ── 抽幀 ──────────────────────────────────────────────────────────

def extract_frames(video: Path, timestamps: list[float], outdir: Path) -> list[Path]:
    """用 ffmpeg 抽幀成 JPG，寬度 960。回傳產出的 Path 清單。"""
    outdir.mkdir(parents=True, exist_ok=True)

    def _extract_one(t: float) -> Path | None:
        out_path = outdir / f"frame_{t:.1f}.jpg"
        cmd = [
            "ffmpeg", "-ss", str(t), "-i", str(video),
            "-frames:v", "1", "-q:v", "2",
            "-vf", (
                f"scale='min(960,iw)':"
                "'min(1998,ih*min(960,iw)/iw)'"
            ),
            str(out_path), "-y",
        ]
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode != 0 or not out_path.exists():
            return None
        return out_path

    with ThreadPoolExecutor(max_workers=4) as executor:
        paths = list(executor.map(_extract_one, timestamps))

    # 保留 None 佔位：下游靠位置對應章節，壓縮會讓第 3 章的圖跑到第 2 章。
    return list(paths)


# ── 視覺描述 ──────────────────────────────────────────────────────

def _default_vision_call(image: Path) -> str:
    """組 OpenAI 相容 payload 呼叫本地視覺模型。"""
    url = llm.base_url().rstrip("/") + "/v1/chat/completions"
    llm.assert_local(url)

    with open(image, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    payload = {
        "model": llm.model(),
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "用繁體中文一句話描述這張圖的重點。不要猜測看不到的東西。"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ],
        }],
        "max_tokens": 500,
        "temperature": 0.3,
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    choices = data.get("choices", [])
    if not choices:
        raise FrameError("視覺模型回應無 choices 欄位")

    content = (choices[0].get("message", {}).get("content") or "").strip()
    if not content:
        raise FrameError("視覺模型回傳空描述")

    return content


def describe_frame(image: Path, llm_call: Callable[[Path], str] | None = None) -> str:
    """用本地視覺模型描述圖片，回傳繁體中文一句話。空字串會拋 FrameError。"""
    if llm_call is None:
        result = _default_vision_call(image)
    else:
        result = llm_call(image)

    if not result or not result.strip():
        raise FrameError("視覺模型回傳空描述")

    return result.strip()
