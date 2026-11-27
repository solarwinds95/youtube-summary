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


MIN_FRAME_GAP = 5.0
MAX_FRAMES = 100


def frame_budget(duration_sec: float, n_chapters: int = 1, max_frames: int = MAX_FRAMES) -> int:
    """How many frames the whole video gets.

    One frame per MIN_FRAME_GAP seconds, but never fewer than one per chapter
    and never more than max_frames. The previous step function gave a 30 s
    clip 30 frames (one per second, near-identical images that carry no extra
    information) and jumped from 80 to 100 as the duration crossed 600 s.
    """
    if duration_sec <= 0:
        return 1
    by_density = int(duration_sec // MIN_FRAME_GAP) + 1
    return max(1, min(max_frames, max(int(n_chapters), by_density)))


def allocate_frames(chapters: list[dict], duration_sec: float, max_frames: int = MAX_FRAMES) -> list[int]:
    """Split the budget across chapters by duration, largest remainder first.

    Returns one count per chapter, in order. Every chapter gets at least one
    frame unless there are more chapters than the budget allows -- in that
    case the longest chapters get the frames and the rest get none, because
    exceeding max_frames is worse than an unillustrated short chapter.
    """
    n = len(chapters)
    if n == 0:
        return []
    budget = frame_budget(duration_sec, n, max_frames)
    lengths = [max(0.0, float(c["end"]) - float(c["start"])) for c in chapters]
    total = sum(lengths) or 1.0

    if n > budget:
        counts = [0] * n
        for i in sorted(range(n), key=lambda i: -lengths[i])[:budget]:
            counts[i] = 1
        return counts

    raw = [budget * L / total for L in lengths]
    counts = [max(1, int(r)) for r in raw]
    while sum(counts) > budget:
        biggest = counts.index(max(counts))
        if counts[biggest] <= 1:
            break
        counts[biggest] -= 1

    leftover = budget - sum(counts)
    if leftover > 0:
        order = sorted(range(n), key=lambda i: (-(raw[i] - int(raw[i])), -lengths[i]))
        for i in order:
            if leftover <= 0:
                break
            counts[i] += 1
            leftover -= 1
    return counts


def pick_timestamps(chapter: dict, chapter_text: str, count: int = 0) -> list[float]:
    """決定該章要抽哪些時間點。回傳清單內所有值皆在 [start, end] 內，且不等於 start。

    count > 0 時均勻取 count 個點（不超過可用寬度）；count <= 0 則沿用舊的
    三段式判斷（視覺線索 / 短文 / 預設中點）。
    """
    start = float(chapter["start"])
    end = float(chapter["end"])

    if count > 0:
        span = end - start
        if span <= 0:
            return []
        # 均勻分佈：把章節切成 count+1 等份，取每一份的中點，避免貼邊
        return [round(start + span * (i + 1) / (count + 1), 6) for i in range(count)]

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
