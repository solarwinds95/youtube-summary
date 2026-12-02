"""畫面取樣與視覺描述（ticket 07）。"""

from __future__ import annotations

import logging
import math

import base64
import json
import subprocess
import urllib.error
import urllib.request
import functools
import http.client
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import llm
from .errors import FrameError, LLMError
from .local_guard import _safe_mkdir

log = logging.getLogger(__name__)


VISUAL_CUES = [
    "這張圖", "你看這裡", "如圖", "畫面", "這裡可以看到",
    "look at this", "as you can see", "this chart", "this graph",
]

# 圖片高度上限：某些視覺模型的輸入限制在 1998px。豎屏影片縮到 960 寬後
# 高度可能超限，因此獨立設一個上限，不讓寬度比例決定高度。
MAX_FRAME_HEIGHT = 1998

DEFAULT_VISION_MAX_TOKENS = 4000   # 實測思考用 350-1900，2000 太貼邊
DEFAULT_FRAMES_PER_CHAPTER = 3


def vision_max_tokens() -> int:
    return int(os.environ.get("YT_VISION_MAX_TOKENS", DEFAULT_VISION_MAX_TOKENS))


def frames_per_chapter() -> int:
    """每次呼叫都讀環境變數（不是 module load 時），測試才能 monkeypatch。"""
    return int(
        os.environ.get("YT_VISION_FRAMES_PER_CHAPTER", DEFAULT_FRAMES_PER_CHAPTER)
    )


# ── 取樣策略 ──────────────────────────────────────────────────────

def _has_visual_cue(text: str) -> bool:
    """偵測文字是否包含指涉畫面的關鍵詞。"""
    text_lower = text.lower()
    return any(cue.lower() in text_lower for cue in VISUAL_CUES)


@functools.lru_cache(maxsize=1)
def vision_model() -> str:
    """視覺模型名稱。

    優先序：
    1. 環境變數 YT_VISION_MODEL（手動指定，測試用）
    2. OpenClaw 的 agents.defaults.imageModel（自動跟隨）

    不寫死模型名：今天的視覺模型是 gemma-4-26b，明天的可能是別的。
    換模型只要改 OpenClaw 設定，不用改程式。

    lru_cache：_default_vision_call 每張圖都呼叫這裡，
    不快取的話 30 章 x 3 張 = 90 次 subprocess（每次實測 1.55 秒）。
    """
    env = os.environ.get("YT_VISION_MODEL")
    if env:
        return env
    return _openclaw_image_model()


def _openclaw_image_model() -> str:
    """從 OpenClaw config 讀 imageModel，去掉 provider 前綴。

    實測：`openclaw config get agents.defaults.imageModel` 回
    "ultra-local/gemma-4-26b-a4b-it-qat"，而 /v1/models 要裸 id
    "gemma-4-26b-a4b-it-qat"。所以 rsplit("/", 1)[-1]。
    """
    try:
        out = subprocess.run(
            ["openclaw", "config", "get", "agents.defaults.imageModel"],
            capture_output=True, text=True, timeout=10,
        )
    except FileNotFoundError as e:
        raise FrameError(
            "找不到 openclaw CLI。"
            "修法：設定環境變數 YT_VISION_MODEL 直接指定模型名。"
        ) from e
    except subprocess.TimeoutExpired as e:
        raise FrameError(
            "讀取 OpenClaw imageModel 逾時（10s）。"
            "修法：設定環境變數 YT_VISION_MODEL。"
        ) from e
    if out.returncode != 0 or not out.stdout.strip():
        raise FrameError(
            "無法讀取 OpenClaw 的 imageModel。"
            "修法：設定環境變數 YT_VISION_MODEL，或確認 openclaw CLI 可用。"
        )
    return out.stdout.strip().strip('"').rsplit("/", 1)[-1]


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
# A chapter that points at the screen is worth more frames than a passage of
# pure narration of the same length.
CUE_WEIGHT = 2.0


def frame_budget(duration_sec: float, n_chapters: int = 1, max_frames: int = MAX_FRAMES) -> int:
    """How many frames the whole video gets.

    One frame per MIN_FRAME_GAP seconds, but never fewer than one per chapter
    and never more than max_frames. The previous step function gave a 30 s
    clip 30 frames (one per second, near-identical images that carry no extra
    information) and jumped from 80 to 100 as the duration crossed 600 s.
    """
    if duration_sec <= 0:
        return 1
    by_density = max(1, math.ceil(duration_sec / MIN_FRAME_GAP))
    return max(1, min(max_frames, max(int(n_chapters), by_density)))


def plan_frames_from_points(
    chapters: list[dict],
    max_total: int = MAX_FRAMES,
) -> list[list[tuple[float, str]]]:
    """把每章的 visual_points 攤成抽幀計畫：[(秒數, 說明)]，第 i 章一個子清單。

    摘要階段已經指出「哪個重點在第幾秒」，這裡就照著抽 —— 抽幀與摘要因此
    看同一個東西。舊的 allocate_frames 在章節內均勻取點，圖與文字對不上。

    張數由內容決定（LLM 判斷這章有幾個可看的重點），但總量受 max_total 限制：
    一部片幾百張圖既拖慢處理也讓 PDF 難以閱讀。超量時按各章原有張數
    等比例縮減，保留每章至少一張（有重點的章節不該被砍光）。

    沒有視覺重點的章節回空清單：純口述內容截一張圖只會干擾閱讀。
    """
    plans: list[list[tuple[float, str]]] = []
    for c in chapters:
        pts = c.get("visual_points") or []
        plans.append([(float(t), str(n)) for t, n in pts if n])

    total = sum(len(p) for p in plans)
    if total <= max_total:
        return plans

    # 等比例縮減。用比例而非「砍尾巴」：尾巴永遠是最後幾章，
    # 那會讓前半段完整、後半段全部沒圖。
    live = [i for i, p in enumerate(plans) if p]
    if not live:
        return plans
    ratio = max_total / total
    trimmed: list[list[tuple[float, str]]] = [[] for _ in plans]
    remaining = max_total
    for idx in live:
        keep = max(1, int(len(plans[idx]) * ratio))
        keep = min(keep, len(plans[idx]))
        trimmed[idx] = plans[idx][:keep]
        remaining -= keep

    # 縮減後若還有餘裕（整數截斷造成），補回給最長的章節。
    if remaining > 0:
        for idx in sorted(live, key=lambda i: -len(plans[i])):
            while remaining > 0 and len(trimmed[idx]) < len(plans[idx]):
                trimmed[idx].append(plans[idx][len(trimmed[idx])])
                remaining -= 1
    return trimmed


def allocate_frames(
    chapters: list[dict],
    duration_sec: float,
    max_frames: int = MAX_FRAMES,
    cue_flags: list[bool] | None = None,
) -> list[int]:
    """Split the budget across chapters, largest remainder first.

    A chapter's share is proportional to its duration, doubled when the text
    points at something on screen (CUE_WEIGHT). The total never exceeds the
    budget.

    A zero-length chapter gets nothing. There is no span to sample from, and
    giving it the one-per-chapter floor takes a frame away from a chapter
    that has content: five empty spans beside one 45 s chapter used to leave
    the real chapter with 5 frames out of 10.

    A live chapter always gets at least one frame, so when the budget cannot
    cover them all the longest ones win and the rest get none -- overrunning
    max_frames is worse than an unillustrated short chapter.

    The while loop is not dead code. max(1, ...) lifts every chapter whose
    exact share is below one, and those lifts can push the total past the
    budget: two half-second chapters beside one of 44 s ask for 10 frames but
    the floor makes 11, and the loop takes the extra back from the largest
    allocation.
    """
    n = len(chapters)
    if n == 0:
        return []
    if cue_flags is None:
        cue_flags = [False] * n
    if len(cue_flags) != n:
        raise ValueError(
            f"cue_flags has {len(cue_flags)} entries but there are {n} chapters"
        )
    lengths = [max(0.0, float(c["end"]) - float(c["start"])) for c in chapters]
    live = [i for i in range(n) if lengths[i] > 0]
    if not live:
        return [0] * n
    # Count only chapters that can be illustrated: an empty span cannot take a
    # frame, and letting it inflate the one-per-chapter floor would push the
    # budget past the point where MIN_FRAME_GAP means anything.
    budget = frame_budget(duration_sec, len(live), max_frames)
    if len(live) > budget:
        counts = [0] * n
        for i in sorted(live, key=lambda i: -lengths[i])[:budget]:
            counts[i] = 1
        return counts

    weights = [lengths[i] * (CUE_WEIGHT if cue_flags[i] else 1.0) for i in range(n)]
    total = sum(weights[i] for i in live)
    raw = [budget * weights[i] / total if lengths[i] > 0 else 0.0 for i in range(n)]
    counts = [max(1, int(raw[i])) if lengths[i] > 0 else 0 for i in range(n)]

    while sum(counts) > budget:
        biggest = counts.index(max(counts))
        if counts[biggest] <= 1:
            break
        counts[biggest] -= 1

    leftover = budget - sum(counts)
    if leftover > 0:
        def remainder(i: int) -> float:
            # A chapter lifted to 1 by the floor already has more than its
            # share; it goes to the back of the queue for the leftovers.
            return raw[i] - int(raw[i]) if raw[i] >= 1 else -1.0

        for i in sorted(live, key=lambda i: (-remainder(i), -lengths[i])):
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

def extract_frames(video: Path, timestamps: list[float],
                   outdir: Path, root: Path | None = None) -> list[Path | None]:
    """用 ffmpeg 抽幀成 JPG，寬度 960。

    回傳的 list 與 timestamps 等長，抽失敗的位置是 None（不是壓縮掉）。
    呼叫端要靠位置對應章節；壓縮會讓第 3 章的圖跑到第 2 章。
    """
    outdir = _safe_mkdir(outdir, root=root if root is not None else outdir)

    def _extract_one(t: float) -> Path | None:
        out_path = outdir / f"frame_{t:.1f}.jpg"
        cmd = [
            "ffmpeg", "-ss", str(t), "-i", str(video),
            "-frames:v", "1", "-q:v", "2",
            "-vf", (
                "scale='min(960,iw)':"
                "'min(1998,ih*min(960,iw)/iw)'"
            ),
            str(out_path), "-y",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            return None      # 單張失敗不影響其他張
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
        "model": vision_model(),
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "用繁體中文一句話描述這張圖的重點。不要猜測看不到的東西。"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ],
        }],
        "max_tokens": vision_max_tokens(),
        "temperature": 0.3,
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(req, timeout=llm.DEFAULT_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise FrameError(
            f"視覺模型 {vision_model()} 回應 HTTP {e.code}。"
            f"修法：確認該模型可接受圖片輸入。"
        ) from e
    except urllib.error.URLError as e:
        raise FrameError(
            f"無法連線視覺模型 {vision_model()}（{llm.base_url()}）：{e.reason}。"
            f"修法：確認 LM Studio 在跑、模型已載入。"
        ) from e
    except TimeoutError as e:
        raise FrameError(
            f"視覺模型 {vision_model()} 逾時（{llm.DEFAULT_TIMEOUT}s）。"
            f"修法：提高 timeout，或換小一點的視覺模型。"
        ) from e
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        # 非 UTF-8 位元組在 .decode() 會拋 UnicodeDecodeError，
        # 不是 JSON 錯誤但同樣是「回應格式不對」。
        raise FrameError(
            f"視覺模型 {vision_model()} 的回應不是合法 JSON：{e}。"
            f"修法：確認 LM Studio 回傳的是 chat completion 格式。"
        ) from e
    except (OSError, http.client.HTTPException) as e:
        # 必須放最後。URLError 與 TimeoutError 都是 OSError 的子類別，
        # 排在前面會讓它們變死碼。
        raise FrameError(
            f"視覺模型 {vision_model()} 連線中斷（{type(e).__name__}）：{e}。"
            f"修法：確認 LM Studio 穩定在跑。"
        ) from e

    # 契約：這個函式只拋 FrameError。回應結構不對時不能讓
    # TypeError / AttributeError 穿出——呼叫端的逐張降級靠這個假設。
    if not isinstance(data, dict):
        raise FrameError(
            f"視覺模型 {vision_model()} 的回應不是物件"
            f"（{type(data).__name__}）。"
            f"修法：確認是 OpenAI 相容端點。"
        )

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise FrameError("視覺模型回應無 choices 欄位")

    first = choices[0]
    if not isinstance(first, dict):
        raise FrameError(
            f"視覺模型 {vision_model()} 的 choices[0] 不是物件"
            f"（{type(first).__name__}）。修法：確認端點格式。"
        )

    message = first.get("message")
    if not isinstance(message, dict):
        raise FrameError(
            f"視覺模型 {vision_model()} 的 message 不是物件"
            f"（{type(message).__name__}）。修法：確認端點格式。"
        )

    raw_content = message.get("content")
    if raw_content is not None and not isinstance(raw_content, str):
        raise FrameError(
            f"視覺模型 {vision_model()} 的 content 不是字串"
            f"（{type(raw_content).__name__}）。修法：確認端點格式。"
        )

    content = (raw_content or "").strip()
    if not content:
        raise FrameError("視覺模型回傳空描述")

    return content


def verify_vision_env(probe: Callable[[], str] | None = None) -> None:
    """確認視覺模型可用。不可用就拋 FrameError。

    兩項檢查：
    1. GET {base}/v1/models，確認 vision_model() 回傳的 id 在清單裡
    2. 造一張 320x180 純色 JPEG，實際呼叫一次，要求非空回覆

    probe 參數是測試注入用；正式路徑傳 None，走真的 _default_vision_call。
    """
    # vision 必須在 try 之前賦值：except 的訊息裡用到它。
    # 在 try 內才賦值的話，連線錯誤會變成 UnboundLocalError。
    vision = vision_model()

    url = llm.base_url().rstrip("/") + "/v1/models"

    # 安全守衛：與 _default_vision_call、llm.chat 一致。
    # 少了這個，非本地端點會在守衛觸發前先收到 GET 請求（資訊洩漏）。
    # USER.md 的要求：合規性必須是程式斷言，不是文件規則。
    try:
        llm.assert_local(url)
    except LLMError as e:
        raise FrameError(
            f"視覺模型 {vision} 的端點不是本地：{e}。"
            f"修法：把 YT_LLM_BASE_URL 指向本地端點（見 llm 的 host 白名單）。"
        ) from e

    req = urllib.request.Request(url, headers={"Accept": "application/json"})

    try:
        with urllib.request.urlopen(req, timeout=llm.DEFAULT_TIMEOUT) as resp:
            models = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise FrameError(
            f"查詢視覺模型清單失敗 HTTP {e.code}（要驗的模型：{vision}）。"
            f"修法：確認 LM Studio 在跑。"
        ) from e
    except urllib.error.URLError as e:
        raise FrameError(
            f"無法連線視覺模型 {vision}（{llm.base_url()}）：{e.reason}。"
            f"修法：確認 LM Studio 在跑、模型已載入。"
        ) from e
    except TimeoutError as e:
        raise FrameError(
            f"查詢視覺模型清單逾時（{llm.DEFAULT_TIMEOUT}s，要驗的模型：{vision}）。"
            f"修法：檢查網路或提高 timeout。"
        ) from e
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        # 非 UTF-8 位元組會在 .decode() 拋 UnicodeDecodeError，
        # 那不是 JSON 錯誤但同樣是「端點回應格式不對」。
        raise FrameError(
            f"/v1/models 回應不是合法 JSON（要驗的模型：{vision}）：{e}。"
            f"修法：確認是 OpenAI 相容端點（應回 {{'data': [...]}}）。"
        ) from e
    except (OSError, http.client.HTTPException) as e:
        # 必須放最後：URLError 與 TimeoutError 都是 OSError 的子類別。
        raise FrameError(
            f"查詢視覺模型清單時連線中斷（{type(e).__name__}，"
            f"要驗的模型：{vision}）：{e}。修法：確認 LM Studio 穩定在跑。"
        ) from e

    # /v1/models 回傳合法但不是物件（例如 list）時，.get 會 AttributeError。
    # 那不是「模型不可用」，而是端點不是 OpenAI 相容格式——要包成 FrameError。
    if not isinstance(models, dict):
        raise FrameError(
            f"/v1/models 回應不是物件（{type(models).__name__}），"
            f"要驗的模型：{vision}。"
            f"修法：確認是 OpenAI 相容端點（應回 {{'data': [...]}}）。"
        )
    data = models.get("data")
    if not isinstance(data, list):
        raise FrameError(
            f"/v1/models 的 data 欄位不是清單（{type(data).__name__}），"
            f"要驗的模型：{vision}。"
            f"修法：確認是 OpenAI 相容端點。"
        )
    # 只留字串 id：非字串（int/None）會讓 ', '.join() 拋 TypeError。
    model_ids = [
        m["id"] for m in data
        if isinstance(m, dict) and isinstance(m.get("id"), str)
    ]
    if vision not in model_ids:
        raise FrameError(
            f"視覺模型不可用：{vision} 不在 /v1/models。\n"
            f"目前載入的模型：{', '.join(model_ids) if model_ids else '(空)'}\n"
            f"{vision} 來自 OpenClaw 的 agents.defaults.imageModel。\n"
            f"修法：載入該模型，或設定環境變數 YT_VISION_MODEL 指向已載入的模型。"
        )

    def _probe_message() -> str:
        """探測失敗的統一訊息。真呼叫與注入的 probe 兩條分支共用。"""
        return (
            f"視覺模型 {vision} 無法描述圖片：回覆為空。\n"
            f"可能是 token 預算不足（目前 YT_VISION_MAX_TOKENS="
            f"{vision_max_tokens()}）。\n"
            f"修法：提高 YT_VISION_MAX_TOKENS，或確認該模型支援圖片輸入。\n"
            f"（模型來自 OpenClaw 的 agents.defaults.imageModel；"
            f"可用 YT_VISION_MODEL 覆寫）"
        )

    if probe is None:
        import io
        import tempfile

        from PIL import Image

        img = Image.new("RGB", (320, 180), color=(128, 128, 128))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)

        with tempfile.TemporaryDirectory() as td:
            probe_path = Path(td) / "_vision_probe.jpg"
            probe_path.write_bytes(buf.getvalue())
            try:
                _default_vision_call(probe_path)
            except FrameError as e:
                # 只改寫「回傳空描述」。其餘（HTTPError、URLError、逾時、
                # JSON 錯誤）必須原樣上拋——01 已把它們包成含具體原因的
                # FrameError，一律改寫成「token 預算不足」會把真正原因蓋掉。
                if "回傳空描述" not in str(e):
                    raise
                raise FrameError(_probe_message()) from e
    else:
        result = probe()
        if not result or not result.strip():
            raise FrameError(_probe_message())


def describe_frame(image: Path, llm_call: Callable[[Path], str] | None = None) -> str:
    """用本地視覺模型描述圖片，回傳繁體中文一句話。空字串會拋 FrameError。"""
    if llm_call is None:
        result = _default_vision_call(image)
    else:
        result = llm_call(image)

    if not result or not result.strip():
        raise FrameError("視覺模型回傳空描述")

    return result.strip()


def describe_chapter_frames(
    chapter_frames: list[Path],
    per_chapter: int | None = None,
    llm_call: Callable[[Path], str] | None = None,
) -> list[str]:
    """每章選 N 張描述。單張 FrameError 跳過，不讓整份文件失敗。

    LLMError（例如不合規端點）不在這裡捕捉：那是拒絕，不是單張失敗，必須中止。

    per_chapter 為 None 時每次呼叫都讀 frames_per_chapter()，
    測試才能用 monkeypatch 改環境變數。
    """
    if per_chapter is None:
        per_chapter = frames_per_chapter()
    n = len(chapter_frames)
    if n == 0 or per_chapter <= 0:
        return []
    if n <= per_chapter:
        picked = list(range(n))
    elif per_chapter == 1:
        picked = [0]
    else:
        # 用 round 而非 int：int 會把 n=4、per=3 選成 [0,1,3]，前段擠在一起。
        picked = sorted({round(i * (n - 1) / (per_chapter - 1))
                         for i in range(per_chapter)})

    out: list[str] = []
    for i in picked:
        try:
            out.append(describe_frame(chapter_frames[i], llm_call=llm_call))
        except FrameError as e:
            log.warning("第 %d 張描述失敗，跳過：%s", i, e)
    if len(out) < len(picked):
        log.warning("只成功 %d/%d 張", len(out), len(picked))
    return out
