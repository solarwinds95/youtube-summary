"""Whisper 轉錄（seam 1：不分段路徑 + seam 2：分段、單段轉錄、繁中轉換）。

本模組負責「被呼叫時正確轉錄單一或分段音檔」。
provenance 標記由呼叫端負責；本模組只保證回傳結構不含 provenance 欄位。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from youtube_summary.vtt import to_taiwan
from youtube_summary.textnorm import normalize_punct


from .errors import TranscribeError
class NoAudioTrack(Exception):
    """檔案無音軌（合法輸入，只是沒有可轉錄內容）。"""


# Resolved at call time, not import time: the venv lives in the user's home and
# a hardcoded absolute path would point at someone else's machine. The env var
# wins; this is the fallback when it is unset.
def _mlx_asr_python_default() -> str:
    return str(Path.home() / ".openclaw" / "tools" / "mlx-asr-venv" / "bin" / "python")

# 呼叫專屬 venv 的 python，執行這段腳本；stdout 必須只有一行 JSON。
_MLX_ASR_SCRIPT = '''
import json, sys
import mlx_whisper
prompt = sys.argv[2] if len(sys.argv) > 2 else ""
model = sys.argv[3]
lang = sys.argv[4]
r = mlx_whisper.transcribe(sys.argv[1], path_or_hf_repo=model,
                           language=lang or None,
                           initial_prompt=prompt or None)
out = [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in r.get("segments", [])]
print(json.dumps({"language": r.get("language") or "", "segments": out}, ensure_ascii=False))
'''

DEFAULT_WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"
_WHISPER_TIMEOUT_SEC = 600


def resolve_whisper_model(explicit: str | None = None) -> str:
    """明確參數 > 環境變數 YT_WHISPER_MODEL > 預設。三層優先序。"""
    if explicit:
        return explicit
    env = os.environ.get("YT_WHISPER_MODEL", "").strip()
    if env:
        return env
    return DEFAULT_WHISPER_MODEL


def _build_initial_prompt(vocabulary: list[str], language: str | None = None) -> str:
    """組 whisper 的 initial_prompt。

    language 為 None/""/en/de/fr/nl 時不給語言基底（中立，只給詞彙）；
    zh/ja/ko 時給對應語言的提示句。

    whisper 沒有 zh-tw 語言碼，繁體字形只能靠 prompt 引導；這是 MEMORY.md
    記載的既有做法，但先前只寫在 CLI 參數裡，程式路徑完全沒用。

    專有名詞清單來自影片標題——中文財經影片的標題幾乎一定會提到主要
    公司或產品（Gemini、Google），把那些字餵進去能降低 ASR 把
    Gemini 聽成 Germanai 這類錯誤。實測 Germanai、MASKER、DiMai 三個
    錯字都是這樣來的，摘要模型照抄，讀者看到的是錯的人名。
    """
    if language == "zh":
        base = "以下是繁體中文的對話內容，請使用繁體中文輸出。"
    elif language == "ja":
        base = "以下は日本語の対話内容です。"
    elif language == "ko":
        base = "다음은 한국어 대화 내용입니다."
    else:
        # None, "", en/de/fr/nl: 中立，不給語言基底句
        base = ""
    words = [w.strip() for w in vocabulary if w and w.strip()]
    if not words:
        return base
    return f"{base}可能出現的專有名詞：{'、'.join(words)}。"


def _mlx_asr_python() -> str:
    """回傳可執行 mlx_whisper 的 python 路徑。

    優先讀 `MLX_ASR_PYTHON` 環境變數，否則用預設路徑；
    路徑不存在時拋 TranscribeError，訊息含 `MLX_ASR_PYTHON`。
    """
    py = os.environ.get("MLX_ASR_PYTHON") or _mlx_asr_python_default()
    if not os.path.exists(py):
        raise TranscribeError(f"MLX_ASR_PYTHON 路徑不存在：{py}")
    return py


# 影片標題裡的英文專有名詞。至少 3 個字元，避免把 AI、US 這類兩碼縮寫
# 餵給 whisper —— 太短的字會讓模型在不相關的地方也硬塞進去。
_VOCAB_RE = re.compile(r"[A-Za-z][A-Za-z0-9.\-]{2,}")


def extract_vocabulary(title: str) -> list[str]:
    """從影片標題抽英文專有名詞，給 whisper 當 initial_prompt 的提示。

    只抽英文：中文的專有名詞 whisper 本來就聽得比較準，出錯的多是
    Gemini → Germanai、DeepMind → DiMai 這種英轉音的案例。
    """
    return sorted(set(_VOCAB_RE.findall(title or "")))


def _run_whisper(seg: Path, initial_prompt: str = "",
                 language: str | None = None) -> dict:
    """對單一分段跑 mlx_whisper，回傳 {"language": str, "segments": list[dict]}。

    language 為 None 或 "" 時讓 whisper 自動偵測。
    模型由 resolve_whisper_model() 決定（明確 > 環境變數 > 預設）。
    """
    py = _mlx_asr_python()
    model = resolve_whisper_model()
    result = subprocess.run(
        [py, "-c", _MLX_ASR_SCRIPT, str(seg), initial_prompt,
         model, language or ""],
        capture_output=True, text=True, timeout=_WHISPER_TIMEOUT_SEC,
    )
    if result.returncode != 0:
        raise TranscribeError(
            f"mlx_whisper 執行失敗（rc={result.returncode}）："
            f"{result.stderr.strip()[:300]}"
        )

    # stdout 應只有一行 JSON。若 mlx_whisper 等 library 把進度訊息
    # 印到 stdout，取最後一個非空白行再解析，避免被前面的雜訊污染。
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    payload = lines[-1] if lines else ""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, ValueError) as exc:
        raise TranscribeError(
            f"無法解析轉錄輸出（{exc}）：stdout={result.stdout[:200]!r}"
        )

    detected = str(data.get("language") or "")
    rows = data.get("segments") or []
    return {
        "language": detected,
        "segments": [
            {"start": float(r["start"]), "end": float(r["end"]), "text": str(r["text"])}
            for r in rows
        ],
    }


def _duration_sec(audio: Path) -> float:
    """用 ffprobe 取得音檔總時長（秒）。"""
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(audio)],
        capture_output=True, text=True, timeout=30,
    )
    if raw.returncode != 0:
        raise TranscribeError(
            f"ffprobe 無法讀取時長：{audio.name}；stderr={raw.stderr.strip()[:200]}"
        )
    try:
        total = float(raw.stdout.strip())
    except ValueError:
        raise TranscribeError(
            f"無法取得音訊長度：{audio.name}；ffprobe stdout={raw.stdout!r}"
        )
    if total <= 0:
        raise TranscribeError("音訊長度為 0")
    return total


def _ensure_pcm_wav(audio: Path, workdir: Path) -> Path:
    """確保是 16-bit PCM WAV（16 kHz mono）；不是就轉。probe 失敗必須明確報錯。

    損壞或非音訊檔案 → TranscribeError；無音軌 → NoAudioTrack。
    """
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_name,sample_rate,channels",
         "-of", "csv=p=0", str(audio)],
        capture_output=True, text=True, timeout=30,
    )
    if probe.returncode != 0:
        raise TranscribeError(
            f"ffprobe 無法讀取音訊：{audio.name}；stderr={probe.stderr.strip()[:200]}"
        )
    if not probe.stdout.strip():
        # 無音軌（例如純畫面 mp4）：returncode=0 但 stdout 為空。
        raise NoAudioTrack(f"檔案無音軌：{audio.name}")

    parts = probe.stdout.strip().split(",")
    if len(parts) < 3:
        raise TranscribeError(f"ffprobe 輸出格式異常：{probe.stdout!r}")

    if parts[:3] == ["pcm_s16le", "16000", "1"]:
        return audio

    target = workdir / (audio.stem + "_pcm.wav")
    subprocess.run(
        ["ffmpeg", "-i", str(audio), "-ar", "16000", "-ac", "1",
         "-c:a", "pcm_s16le", "-y", str(target)],
        capture_output=True, timeout=300, check=True,
    )
    return target


def _split(audio: Path, workdir: Path, segment_sec: int) -> list[Path]:
    """將音檔切成不超過 segment_sec 秒的片段。

    必須是 WAV 16k mono 才能用 `-c copy`；若輸入不是，先轉成 PCM WAV。
    音檔長度 <= segment_sec 時不分段，回 [audio]。
    """
    total = _duration_sec(audio)
    if total <= segment_sec:
        return [audio]

    pcm = _ensure_pcm_wav(audio, workdir)

    # 切段：seg_000.wav, seg_001.wav, ...（半開區間 [start, start+segment_sec)）
    #
    # 先清掉同目錄舊的 seg_*.wav（2026-12-04 盲審抓到）：這支函式原本直接
    # glob 出所有 seg_*.wav，同一支影片在上次失敗後重跑時，上一次的殘留會被
    # 一起轉錄。實測新音檔切 3 段、殘留 7 段，回傳 10 段。
    #
    # 注意：這裡不能吞 OSError（第二輪盲審抓到）。若某個舊段刪不掉（檔案被
    # 鎖住、權限不足），吞掉之後 glob 仍會撿到它，於是它被送進 ASR，最後才由
    # transcribe() 的 finally 以 PermissionError 爆出，而 cli.py 只記成
    # kind="unknown" —— 錯誤訊息指向錯誤的地方。刪不掉就當場報錯，讓呼叫端
    # 知道是「舊檔清不掉」，而不是「ASR 壞了」。
    for stale in workdir.glob("seg_*.wav"):
        try:
            stale.unlink()
        except OSError as exc:
            raise TranscribeError(
                f"無法清除舊的分段檔 {stale.name}：{exc}（請檢查權限或是否被其他程序佔用）"
            ) from exc

    out_pattern = str(workdir / "seg_%03d.wav")
    subprocess.run(
        ["ffmpeg", "-i", str(pcm), "-f", "segment",
         "-segment_time", str(segment_sec),
         "-c", "copy", out_pattern],
        capture_output=True, timeout=300, check=True,
    )

    segs = sorted(workdir.glob("seg_*.wav"))
    return segs


def _silence_ratio(seg: Path) -> float:
    """回傳 [0.0, 1.0]：靜音時長 / 音訊總時長。

    作法：
      1. ffprobe 取 format=duration 作為 total；
         parse 失敗（N/A 或空字串）→ TranscribeError，訊息含 ffprobe stdout；
         total <= 0 → TranscribeError("音訊長度為 0")。
      2. ffmpeg -i <seg> -af silencedetect=noise=-30dB:d=0.5 -f null -
         解析 stderr 的 silence_duration: X 行，加總成 silent_total。
      3. 回傳 min(silent_total / total, 1.0)。

    silencedetect 的輸出在 stderr，不是 stdout。
    """
    # 1) 取總時長
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(seg)],
        capture_output=True, text=True, timeout=30,
    )
    if raw.returncode != 0:
        raise TranscribeError(
            f"ffprobe 無法讀取時長：{seg.name}；stderr={raw.stderr.strip()[:200]}"
        )
    try:
        total = float(raw.stdout.strip())
    except ValueError:
        # ffprobe 可能回 "N/A" 或空字串（無音軌、損壞檔）
        raise TranscribeError(
            f"無法取得音訊長度：{seg.name}；ffprobe stdout={raw.stdout!r}"
        )
    if total <= 0:
        raise TranscribeError("音訊長度為 0")

    # 2) 取靜音段總長（silencedetect 的輸出在 stderr）
    det = subprocess.run(
        ["ffmpeg", "-i", str(seg), "-af",
         "silencedetect=noise=-30dB:d=0.5", "-f", "null", "-"],
        capture_output=True, text=True, timeout=120,
    )
    if det.returncode != 0:
        raise TranscribeError(
            f"silencedetect 失敗：{seg.name}；stderr={det.stderr.strip()[:200]}"
        )

    silent_total = 0.0
    for line in det.stderr.splitlines():
        if "silence_duration:" in line:
            try:
                silent_total += float(
                    line.split("silence_duration:")[1].strip()
                )
            except ValueError:
                continue

    # 3) 比例，上限 1.0
    return min(silent_total / total, 1.0)


def _is_silent(seg: Path) -> bool:
    """判定是否整段靜音。閾值 0.9 寫在這個函式裡。"""
    return _silence_ratio(seg) >= 0.9



def _has_audio_track(audio: Path) -> bool:
    """偵測檔案是否包含音軌；無音軌（例如純畫面 mp4）回 False。"""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(audio)],
        capture_output=True, text=True, timeout=30,
    )
    return bool(probe.stdout.strip())


def _transcribe_one(seg: Path, seg_index: int, segment_sec: int,
                    vocabulary: list[str] | None = None,
                    language: str | None = None) -> tuple[list[dict], str]:
    """轉錄單一分段，回傳 (rows, detected_lang)。

    detected_lang 來自 whisper 回應的 language 欄位：
    明確指定時與指定值一致，自動偵測時為該段的實際語言。
    """
    if not _has_audio_track(seg):
        raise NoAudioTrack(f"檔案無音軌：{seg.name}")
    if _is_silent(seg):
        return [], ""
    payload = _run_whisper(
        seg, _build_initial_prompt(vocabulary or [], language), language
    )
    detected = payload["language"]
    rows = payload["segments"]
    if not any(r["text"].strip() for r in rows):
        return [], detected
    offset = seg_index * segment_sec
    return [
        {"start": offset + r["start"],
         "end": offset + r["end"],
         "text": to_taiwan(r["text"], detected) if detected == "zh" else r["text"]}
        for r in rows
    ], detected


def transcribe_detect(audio: Path, workdir: Path, segment_sec: int = 600,
                      vocabulary: list[str] | None = None,
                      language: str | None = None) -> tuple[list[dict], str]:
    """與 transcribe() 相同，但額外回傳主要偵測語言。

    多段時取第一段的偵測值（spec-transcribe §5.2）。
    """
    if segment_sec <= 0:
        raise TranscribeError("segment_sec must be positive")
    if not audio.exists():
        raise TranscribeError(f"音檔不存在：{audio}")
    if not workdir.is_dir():
        raise TranscribeError(f"workdir 不存在（不自動建立）：{workdir}")

    total = _duration_sec(audio)

    segs: list[Path] = []
    out: list[dict] = []
    # _ensure_pcm_wav 可能產生一個 <stem>_pcm.wav（非 16k mono 的來源）。
    # 148 分鐘的音檔那份是 271 MB，轉錄完就沒用了（2026-12-04 加入清理）。
    pcm_produced: Path | None = None
    try:
        if total <= segment_sec:
            segs = [audio]
        else:
            pcm_maybe = workdir / (audio.stem + "_pcm.wav")
            segs = _split(audio, workdir, segment_sec)
            if pcm_maybe.exists() and pcm_maybe.resolve() not in {s.resolve() for s in segs}:
                pcm_produced = pcm_maybe
        detected_main = ""
        for i, seg in enumerate(segs):
            rows_i, lang_i = _transcribe_one(seg, i, segment_sec, vocabulary, language)
            out.extend(rows_i)
            if not detected_main and lang_i:
                detected_main = lang_i
        # 使用者明確指定時以它為準（spec-transcribe §5.2）
        if language:
            detected_main = language
    except NoAudioTrack:
        return [], ""
    finally:
        if len(segs) > 1:
            for seg in segs:
                seg.unlink(missing_ok=True)
        # PCM 轉檔只在「切過段」時產生，用完就刪。單段情況 audio 本身就是
        # 呼叫端下載的音檔，不能刪（那是 fetch_audio 的回傳值）。
        if pcm_produced is not None:
            pcm_produced.unlink(missing_ok=True)

    # 末段 end 不能超過音檔實際長度（ffmpeg segment 可能產生略微越界的段）
    if out:
        for r in out:
            if r["end"] > total:
                r["end"] = total

    # 標點正規化：兩側皆為 CJK 的半形標點轉全形（在 to_taiwan 之後）
    for r in out:
        r["text"] = normalize_punct(r["text"])
    return out, detected_main


def transcribe(audio: Path, workdir: Path, segment_sec: int = 600,
               vocabulary: list[str] | None = None,
               language: str | None = None) -> list[dict]:
    """轉錄音檔（向後相容的介面，只回 rows）。

    詳細見 transcribe_detect()。
    """
    return transcribe_detect(audio, workdir, segment_sec, vocabulary, language)[0]
