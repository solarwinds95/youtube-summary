"""TDD tests for transcribe seam 1: 不分段轉錄路徑。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def test_segment_sec_zero_raises(tmp_path: Path) -> None:
    from youtube_summary.transcribe import transcribe, TranscribeError

    with pytest.raises(TranscribeError, match="segment_sec"):
        transcribe(tmp_path / "x.wav", tmp_path, segment_sec=0)


def test_missing_audio_raises(tmp_path: Path) -> None:
    from youtube_summary.transcribe import transcribe, TranscribeError

    with pytest.raises(TranscribeError):
        transcribe(tmp_path / "nope.wav", tmp_path)


def test_missing_workdir_raises(tmp_path: Path) -> None:
    from youtube_summary.transcribe import transcribe, TranscribeError

    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    with pytest.raises(TranscribeError):
        transcribe(audio, tmp_path / "no_such_dir")


def test_mlx_asr_python_missing_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    from youtube_summary.transcribe import _mlx_asr_python, TranscribeError

    monkeypatch.setenv("MLX_ASR_PYTHON", "/nonexistent/python")
    with pytest.raises(TranscribeError, match="MLX_ASR_PYTHON") as excinfo:
        _mlx_asr_python()
    assert isinstance(excinfo.value, RuntimeError)


@pytest.mark.integration
def test_real_transcription(tmp_path: Path) -> None:
    import subprocess

    from youtube_summary.transcribe import transcribe

    audio = tmp_path / "speech.wav"
    aiff = audio.with_suffix(".aiff")
    try:
        subprocess.run(
            ["say", "-v", "Meijia", "今天天氣很好", "-o", str(aiff)],
            check=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("say 超過 120 秒未回應，可能已掛住")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(aiff), "-ar", "16000", "-ac", "1", str(audio)],
            check=True,
            capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    rows = transcribe(audio, tmp_path)
    assert len(rows) >= 1
    assert all({"start", "end", "text"} <= set(r) for r in rows)
    assert any("天氣" in r["text"] for r in rows)


# ── seam 2: 分段 + 單段轉錄 + 繁中轉換 ──


def _make_silent_wav(path: Path, seconds: int = 2) -> None:
    """產生純靜音 WAV（16 kHz mono PCM）。"""
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=16000:cl=mono", "-t", str(seconds),
             "-c:a", "pcm_s16le", str(path)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")


def _make_speech_wav(path: Path, seconds_text: str) -> None:
    """用 say 產中文語音並轉成 16 kHz mono WAV。"""
    aiff = path.with_suffix(".aiff")
    try:
        subprocess.run(
            ["say", "-v", "Meijia", seconds_text, "-o", str(aiff)],
            check=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("say 超過 120 秒未回應，可能已掛住")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(aiff), "-ar", "16000", "-ac", "1",
             str(path)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    aiff.unlink(missing_ok=True)


def _make_loop_wav(path: Path, source_wav: Path, total_seconds: int) -> None:
    """把 source_wav loop 到 total_seconds 秒。"""
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(source_wav),
             "-t", str(total_seconds), "-c", "copy", str(path)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")


@pytest.mark.local_env
def test_short_audio_not_split(tmp_path: Path, monkeypatch) -> None:
    """短音檔（<= segment_sec）不可呼叫 _split（避免多餘 ffmpeg 分段）。"""
    import youtube_summary.transcribe as mod

    src = tmp_path / "say_4s.wav"
    _make_speech_wav(src, "今天天氣很好")
    calls = []
    orig = mod._split

    def spy(*a, **k):
        calls.append(a)
        return orig(*a, **k)

    monkeypatch.setattr(mod, "_split", spy)
    mod.transcribe(src, tmp_path, segment_sec=600)
    assert calls == [], "短音檔不應該呼叫 _split"


@pytest.mark.integration
def test_long_audio_produces_two_segments(tmp_path: Path) -> None:
    """音檔超過 segment_sec 時切成多段，第 2 段 start >= segment_sec。"""
    from youtube_summary.transcribe import transcribe

    # 建立 4 秒語音，loop 到 ~125 秒（超過 segment_sec=60）
    speech = tmp_path / "say_4s.wav"
    _make_speech_wav(speech, "今天天氣很好，我們去公園散步")
    long_audio = tmp_path / "loop_125s.wav"
    _make_loop_wav(long_audio, speech, 125)

    rows = transcribe(long_audio, tmp_path, segment_sec=60)
    assert len(rows) >= 1
    # 第 2 段應該從 ~60 秒開始（或接近）
    assert any(r["start"] >= 58 for r in rows), \
        f"沒有段落從 ~60 秒開始：{[(r['start'], r['end']) for r in rows]}"


@pytest.mark.integration
def test_last_segment_end_clamped(tmp_path: Path) -> None:
    """末段 end 不能超過音檔實際長度。"""
    from youtube_summary.transcribe import transcribe, _duration_sec

    speech = tmp_path / "say_4s.wav"
    _make_speech_wav(speech, "今天天氣很好，我們去公園散步")
    long_audio = tmp_path / "loop_125s.wav"
    _make_loop_wav(long_audio, speech, 125)

    total = _duration_sec(long_audio)
    rows = transcribe(long_audio, tmp_path, segment_sec=60)

    assert all(r["end"] <= total + 1 for r in rows), \
        f"有段落 end 超過音檔長度 {total}: {[r for r in rows if r['end'] > total + 1]}"


@pytest.mark.integration
def test_output_is_traditional_chinese(tmp_path: Path) -> None:
    """輸出必須是繁中（不是簡體）。"""
    from youtube_summary.transcribe import transcribe

    speech = tmp_path / "say_4s.wav"
    _make_speech_wav(speech, "今天天氣很好，我們去公園散步")
    rows = transcribe(speech, tmp_path)
    text = "".join(r["text"] for r in rows)
    # 繁中應不出現明顯簡體字「项目」
    assert "項目" not in text or "專案" in text, f"輸出似非繁中：{text!r}"


# ── seam 3: 靜音檢測（silence detection）──


def test_silence_ratio_pure_silence(tmp_path: Path) -> None:
    """純靜音 ratio ≈ 1.0"""
    from youtube_summary.transcribe import _silence_ratio

    wav = tmp_path / "silent.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=16000:cl=mono", "-t", "2",
             "-c:a", "pcm_s16le", str(wav)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    assert _silence_ratio(wav) >= 0.95


@pytest.mark.local_env
def test_silence_ratio_speech_is_low(tmp_path: Path) -> None:
    """有語音 ratio 應 < 0.9。

    用 macOS 的 `say` 產生語音；ubuntu-latest 沒有這個指令。
    """
    from youtube_summary.transcribe import _silence_ratio

    aiff = tmp_path / "s.aiff"
    wav = tmp_path / "s.wav"
    try:
        subprocess.run(
            ["say", "-v", "Meijia", "今天天氣很好",
             "-o", str(aiff)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("say 超過 120 秒未回應，可能已掛住")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(aiff), "-ar", "16000",
             "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    assert _silence_ratio(wav) < 0.9


def test_zero_duration_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """total <= 0 抛 TranscribeError（ffprobe 回 parse 得出的數值）"""
    from youtube_summary.transcribe import _silence_ratio, TranscribeError
    import subprocess as sp

    class FakeResult:
        returncode = 0
        stdout = "0"
        stderr = ""

    def fake_run(cmd, **kwargs):
        return FakeResult()

    monkeypatch.setattr(sp, "run", fake_run)
    with pytest.raises(TranscribeError, match="長度為 0"):
        _silence_ratio(Path("whatever.wav"))


def test_pure_silence_returns_empty(tmp_path: Path) -> None:
    """純靜音檔 transcribe() 回 []（不幻覺）。

    Runs in CI: pure silence is rejected before the MLX ASR subprocess is
    reached, so it needs only ffmpeg (installed by the workflow). It was
    marked integration, which excluded the only test covering the
    silence-gate -- a regression there would have shipped unnoticed.
    Verified: passes with MLX_ASR_PYTHON pointing at a nonexistent path.
    """
    from youtube_summary.transcribe import transcribe

    wav = tmp_path / "silent.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=16000:cl=mono", "-t", "2",
             "-c:a", "pcm_s16le", str(wav)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    assert transcribe(wav, tmp_path) == []

def test_no_audio_track_short_file_returns_empty(tmp_path):
    """短音檔（<= segment_sec）無音軌時也要回 []，不抛錯。"""
    import subprocess
    from youtube_summary.transcribe import transcribe

    mp4 = tmp_path / "noaudio.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "color=c=black:s=320x240:d=2", "-c:v", "libx264",
             str(mp4)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    assert transcribe(mp4, tmp_path) == []


def test_long_no_audio_track_returns_empty(tmp_path: Path) -> None:
    """镻焦音軌檨（total > segment_sec）走 _split,也要回 [] 不抱錯。"""
    import subprocess
    from youtube_summary.transcribe import transcribe

    mp4 = tmp_path / "noaudio_long.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=3",
             "-c:v", "libx264", str(mp4)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    assert transcribe(mp4, tmp_path, segment_sec=1) == []

# ── 突變殺手測試：每條都對應一處若被竄改會導致所有舊測試仍通過的盲點 ──


def test_is_silent_true_for_pure_silence(tmp_path: Path) -> None:
    """純靜音的 _is_silent 必須是 True（殺手：>= 0.9 改 >= 1.01 要轉紅）。"""
    from youtube_summary.transcribe import _is_silent

    wav = tmp_path / "silent.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=16000:cl=mono", "-t", "2",
             "-c:a", "pcm_s16le", str(wav)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    assert _is_silent(wav) is True


@pytest.mark.local_env
def test_is_silent_false_for_speech(tmp_path: Path) -> None:
    """真語音不能被判為靜音（與純靜音測試成對）。"""
    from youtube_summary.transcribe import _is_silent

    src = tmp_path / "say_4s.wav"
    _make_speech_wav(src, "今天天氣很好")
    assert _is_silent(src) is False


def test_split_respects_segment_sec(tmp_path: Path) -> None:
    """_split(segment_sec=300) 對 600 秒音檔必須切 2 段（殺手：改成固定 60 會變 10 段）。"""
    from youtube_summary.transcribe import _split, _duration_sec

    src = tmp_path / "long.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=16000:cl=mono", "-t", "600",
             "-c:a", "pcm_s16le", str(src)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    segs = _split(src, tmp_path, 300)
    assert len(segs) == 2, f"expected 2 segments, got {len(segs)}"
    for s in segs:
        assert abs(_duration_sec(s) - 300) < 5


@pytest.mark.integration
def test_second_segment_has_absolute_timestamps(tmp_path: Path) -> None:
    """第 2 段的 start 必須 >= segment_sec（殺手：不加 offset 會從 0 開始）。"""
    from youtube_summary.transcribe import transcribe

    seg_sec = 5
    speech = tmp_path / "say.wav"
    _make_speech_wav(speech, "今天天氣很好，我們去公園散步")
    src = tmp_path / "long.wav"
    _make_loop_wav(src, speech, int(seg_sec * 2 + 2))
    rows = transcribe(src, tmp_path, segment_sec=seg_sec)
    second = [r for r in rows if r["start"] >= seg_sec]
    assert len(second) >= 1, \
        f"第 2 段缺絕對時間偏移：{[(r['start'], r['end']) for r in rows]}"


def test_pcm_wav_is_16k_mono(tmp_path: Path) -> None:
    """_ensure_pcm_wav 的輸出必須是 16kHz mono（殺手：16000 改 8000 要轉紅）。"""
    from youtube_summary.transcribe import _ensure_pcm_wav

    src = tmp_path / "44k.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "anullsrc=r=44100:cl=stereo", "-t", "1",
             "-c:a", "pcm_s16le", str(src)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    out = _ensure_pcm_wav(src, tmp_path)
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=sample_rate,channels", "-of", "csv=p=0",
             str(out)],
            capture_output=True, text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffprobe 超過 120 秒未回應，可能已掛住")
    assert probe.stdout.strip() == "16000,1", f"got {probe.stdout!r}"


@pytest.mark.integration
def test_segments_have_no_overlapping_timestamps(tmp_path: Path) -> None:
    """三段以上時，所有段的時間軸必須遞增且不重疊（殺 transcribe 段索引錯位）。"""
    import subprocess
    from youtube_summary.transcribe import transcribe

    seg_sec = 4
    base = tmp_path / "say_4s.wav"
    _make_speech_wav(base, "今天天氣很好，我們去公園散步")
    src = tmp_path / "speech_long.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(base), "-filter_complex",
             f"[0:a]aloop=loop=2:size=2e+09,atrim=0:{seg_sec * 3 + 2}[a]",
             "-map", "[a]", "-ar", "16000", "-ac", "1", str(src)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    rows = transcribe(src, tmp_path, segment_sec=seg_sec)
    starts = [r["start"] for r in rows]
    assert len(starts) >= 3, f"need >=3 rows, got {len(starts)}"
    assert starts == sorted(starts), "時間軸必須遞增"
    for a, b in zip(rows, rows[1:]):
        assert b["start"] >= a["start"], "時間軸不可倒退"
    assert len(starts) == len(set(starts)), (
        "兩段不可共用同一個 start（段索引錯位時，第 2 段會重用第 1 段的 offset）"
    )
    assert starts[-1] >= seg_sec, "後段必須有絕對時間"


def test_corrupt_audio_raises_transcribe_error(tmp_path: Path) -> None:
    """ffprobe 失敗（損壞檔）必須拋 TranscribeError，不可靜默繼續。"""
    import pytest
    from youtube_summary.transcribe import _ensure_pcm_wav, TranscribeError

    bad = tmp_path / "corrupt.wav"
    bad.write_bytes(b"RIFF" + b"\x00" * 40)  # 假 WAV 頭
    with pytest.raises(TranscribeError):
        _ensure_pcm_wav(bad, tmp_path)


def test_ensure_pcm_wav_raises_no_audio_track_not_transcribe_error(tmp_path: Path) -> None:
    """無音軌必須拋 NoAudioTrack（不是 TranscribeError）—— 上層才能回 []。"""
    import subprocess
    import pytest
    from youtube_summary.transcribe import _ensure_pcm_wav, NoAudioTrack

    mp4 = tmp_path / "noaudio.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i",
             "color=c=black:s=320x240:d=2", "-c:v", "libx264",
             str(mp4)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    with pytest.raises(NoAudioTrack):
        _ensure_pcm_wav(mp4, tmp_path)


@pytest.mark.integration
@pytest.mark.local_env
def test_transcribe_does_not_emit_halfwidth_punctuation(tmp_path):
    """端到端：轉錄結果不該含半形標點。

    原本這條驗「半形逗號被轉成全形」，但那個前提不成立（2026-12-04 實測）：
    `say` 把逗號合成為停頓，不是字元，whisper 根本不會輸出逗號 ——
    實測「很好,我們在公園」轉出「很好 我們在公園。」，
    說出「逗號」兩字則轉成「很好的話我們在公園。」。
    沒有逗號可以轉，所以只驗「不會有半形標點漏出來」這個仍成立的性質。

    normalize_punct 本身的全形轉換有單元測試（tests/test_textnorm.py），
    不需要靠 ASR 端到端驗。
    """
    from youtube_summary.transcribe import transcribe

    audio = tmp_path / "speech.wav"
    aiff = audio.with_suffix(".aiff")
    try:
        subprocess.run(
            ["say", "-v", "Meijia", "很好,我們在公園", "-o", str(aiff)],
            check=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("say 超過 120 秒未回應，可能已掛住")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(aiff), "-ar", "16000", "-ac", "1",
             str(audio)],
            check=True, capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("ffmpeg 超過 120 秒未回應，可能已掛住")
    rows = transcribe(audio, tmp_path)
    assert len(rows) >= 1
    joined = " ".join(r["text"] for r in rows)
    assert "," not in joined, f"不該出現半形逗號：{joined!r}"
    assert len(joined.strip()) > 0, "轉錄結果不該是空白"


# ── 切段前清舊 seg_*.wav（2026-12-04） ─────────────────

@pytest.mark.local_env
def test_split_clears_stale_segments(tmp_path):
    """切段前必須清掉殘留的 seg_*.wav，否則舊段會被一起轉錄。

    守的突變：移除清理迴圈 → 這條紅。
    """
    from youtube_summary.transcribe import _split

    audio = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
                    "-ar", "16000", "-ac", "1", str(audio)],
                   check=True, capture_output=True, timeout=60)

    # 先放 7 個殘留，檔名故意排在實際切段之前
    for i in range(7):
        (tmp_path / f"seg_{i:03d}.wav").write_bytes(b"stale")

    segs = _split(audio, tmp_path, 10)
    assert len(segs) == 3, f"25 秒切 10 秒應得 3 段，實際 {len(segs)}（舊段被撿進來）"


@pytest.mark.local_env
def test_split_raises_when_stale_segment_cannot_be_removed(tmp_path, monkeypatch):
    """清不掉的舊段要報錯，不能靜默吞掉。

    第二輪盲審抓到：舊版 except OSError: pass 之後 glob 仍撿到它，
    最後才由 transcribe() 的 finally 以 PermissionError 爆出，錯誤訊息
    指向錯誤的地方。

    守的突變：把 raise 改回 pass → 這條紅。
    """
    from youtube_summary import transcribe as T

    stale = tmp_path / "seg_000.wav"
    stale.write_bytes(b"locked")

    real_unlink = Path.unlink

    def fake_unlink(self, *a, **k):
        if self.name == "seg_000.wav":
            raise PermissionError("locked by another process")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", fake_unlink)

    audio = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
                    "-ar", "16000", "-ac", "1", str(audio)],
                   check=True, capture_output=True, timeout=60)

    with pytest.raises(T.TranscribeError, match="無法清除舊的分段檔"):
        T._split(audio, tmp_path, 10)


@pytest.mark.local_env
def test_pcm_intermediate_removed_after_segmented_transcribe(tmp_path, monkeypatch):
    """切段路徑產生的 _pcm.wav 轉錄完要刪掉。

    148 分鐘的音檔那份是 271 MB（2026-12-04 加入清理）。
    守的突變：把 pcm_produced.unlink 那行拿掉 → 這條紅。
    """
    from youtube_summary import transcribe as T

    audio = tmp_path / "src.wav"
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
                    "-ar", "22050", "-ac", "2", str(audio)],   # 非 16k mono → 會產生 _pcm
                   check=True, capture_output=True, timeout=60)

    pcm = tmp_path / (audio.stem + "_pcm.wav")

    # 讓 _transcribe_one 不真的跑 whisper，只回固定結果
    monkeypatch.setattr(T, "_transcribe_one",
                        lambda seg, i, sec, vocab, language=None: (
                            [{"start": i * sec, "end": i * sec + 1, "text": f"s{i}"}],
                            "zh",
                        ))
    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: False)

    rows = T.transcribe(audio, tmp_path, segment_sec=10)

    assert rows, "應該有轉錄結果"
    assert not pcm.exists(), "_pcm.wav 應該在轉錄完後被刪除"


# ── 工單 10 新增：whisper 參數化 + 逐段偵測 ──


def test_resolve_whisper_model_explicit_wins(monkeypatch):
    """守 MUTATE: resolve_whisper_model 明確參數優先。"""
    from youtube_summary.transcribe import resolve_whisper_model
    monkeypatch.setenv("YT_WHISPER_MODEL", "env-model")
    assert resolve_whisper_model("explicit-model") == "explicit-model"


def test_resolve_whisper_model_env_var(monkeypatch):
    """守 MUTATE: resolve_whisper_model 環境變數層。"""
    from youtube_summary.transcribe import resolve_whisper_model
    monkeypatch.delenv("YT_WHISPER_MODEL", raising=False)
    assert resolve_whisper_model() is not None
    monkeypatch.setenv("YT_WHISPER_MODEL", "env-model")
    assert resolve_whisper_model() == "env-model"


def test_resolve_whisper_model_default(monkeypatch):
    """守 MUTATE: resolve_whisper_model 三者皆無回預設。"""
    from youtube_summary.transcribe import resolve_whisper_model
    monkeypatch.delenv("YT_WHISPER_MODEL", raising=False)
    assert resolve_whisper_model() == "mlx-community/whisper-large-v3-turbo"


def test_run_whisper_passes_model_and_language(monkeypatch):
    """守 MUTATE: _run_whisper 將 model 與 language 傳進 subprocess argv。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")
    captured = {}

    class FakeProc:
        returncode = 0
        stderr = ""
        stdout = '{"language": "zh", "segments": []}'

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeProc()

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    T._run_whisper(__import__("pathlib").Path("/x.wav"), "prompt", language="zh")
    cmd = captured["cmd"]
    # argv: [py, -c, script, seg, prompt, model, language]
    assert cmd[3] == "/x.wav"
    assert cmd[4] == "prompt"
    assert cmd[5] == T.resolve_whisper_model()
    assert cmd[6] == "zh"
    assert cmd[0] == "/usr/bin/python3", f"argv[0] 必須是 _mlx_asr_python()，實際 {cmd[0]!r}"


def test_mlx_asr_script_uses_path_or_hf_repo():
    """守 MUTATE: A1_no_repo_arg。

    _MLX_ASR_SCRIPT 必須真的把 model 傳給 mlx_whisper（path_or_hf_repo），
    而不是只用 argv 收下卻不用。否則 whisper 會退回 tiny。
    """
    from youtube_summary import transcribe as tr

    assert "path_or_hf_repo=model" in tr._MLX_ASR_SCRIPT, (
        "字串沒有把 model 傳給 mlx_whisper（F11：預設是 whisper-tiny）"
    )


def test_mlx_asr_script_language_is_parameterized():
    """守 MUTATE: A4_script_lang_hardcoded。

    字串裡的 language 必須是變數（可參數化），不是寫死的 "zh"。
    呼應 F13：寫死 zh 讓 ja/ko 也被當中文。
    """
    from youtube_summary import transcribe as tr

    script = tr._MLX_ASR_SCRIPT
    assert "language=lang" in script or "language=lang or None" in script, (
        f"字串裡的 language 不是參數：{script[:300]}"
    )
    assert 'language="zh"' not in script, (
        "字串把 language 寫死成 zh（F13 重現）"
    )


def test_run_whisper_returns_dict_with_language(monkeypatch):
    """守 MUTATE: _run_whisper 回傳 {"language", "segments"}。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")

    class FakeProc:
        returncode = 0
        stderr = ""
        stdout = '{"language": "zh", "segments": [{"start": 0.0, "end": 1.0, "text": "hi"}]}'

    def fake_run(cmd, **kwargs):
        return FakeProc()

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    result = T._run_whisper(__import__("pathlib").Path("/x.wav"), "prompt", language="zh")
    assert result["language"] == "zh"
    assert len(result["segments"]) == 1
    assert result["segments"][0]["text"] == "hi"


def test_run_whisper_language_none_becomes_empty_string(monkeypatch):
    """守 MUTATE: _run_whisper language=None 傳 "" 給 subprocess。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")
    captured = {}

    class FakeProc:
        returncode = 0
        stderr = ""
        stdout = '{"language": "", "segments": []}'

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeProc()

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    T._run_whisper(__import__("pathlib").Path("/x.wav"), "prompt", language=None)
    assert captured["cmd"][6] == ""  # language or "" → ""


def test_transcribe_one_returns_tuple(monkeypatch):
    """守 MUTATE: _transcribe_one 每個 return 路徑都是 (list, str) 二元組。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")
    from pathlib import Path

    # silent 路徑
    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: True)
    result = T._transcribe_one(Path("/x.wav"), 0, 600)
    assert isinstance(result, tuple) and len(result) == 2
    assert result == ([], "")

    # no-text 路徑：whisper 回傳空 segments
    monkeypatch.setattr(T, "_is_silent", lambda p: False)
    captured = {}

    class FakeProc:
        returncode = 0
        stderr = ""
        stdout = '{"language": "en", "segments": []}'

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return FakeProc()

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    result = T._transcribe_one(Path("/x.wav"), 0, 600, language="en")
    assert isinstance(result, tuple) and len(result) == 2
    assert result == ([], "en")


def test_transcribe_one_silent_returns_empty_and_empty_lang(monkeypatch):
    """守 MUTATE: _transcribe_one 靜音段回 ([], "")。"""
    from youtube_summary import transcribe as T
    from pathlib import Path

    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: True)
    rows, lang = T._transcribe_one(Path("/x.wav"), 0, 600)
    assert rows == []
    assert lang == ""


def test_transcribe_one_no_text_returns_detected(monkeypatch):
    """守 MUTATE: _transcribe_one 無文字時仍回傳 detected lang。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")
    from pathlib import Path

    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: False)

    class FakeProc:
        returncode = 0
        stderr = ""
        stdout = '{"language": "ja", "segments": []}'

    def fake_run(cmd, **kwargs):
        return FakeProc()

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    rows, lang = T._transcribe_one(Path("/x.wav"), 0, 600)
    assert rows == []
    assert lang == "ja"


def test_transcribe_one_applies_taiwan_only_for_zh(monkeypatch):
    """守 MUTATE: _transcribe_one 非 zh 段不繁化（detected="en"）。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")
    from pathlib import Path

    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: False)

    class FakeProc:
        returncode = 0
        stderr = ""
        stdout = '{"language": "en", "segments": [{"start": 0.0, "end": 1.0, "text": "hello"}]}'

    def fake_run(cmd, **kwargs):
        return FakeProc()

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    rows, lang = T._transcribe_one(Path("/x.wav"), 0, 600, language="en")
    assert lang == "en"
    assert rows[0]["text"] == "hello"  # 不繁化


def test_transcribe_one_applies_taiwan_for_zh(monkeypatch):
    """守 MUTATE: _transcribe_one zh 段呼叫 to_taiwan。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")
    from pathlib import Path

    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: False)

    class FakeProc:
        returncode = 0
        stderr = ""
        def __init__(self, stdout=""):
            self._stdout = stdout
        @property
        def stdout(self):
            return self._stdout

    def fake_run(cmd, **kwargs):
        if "-c" in cmd and any("mlx_whisper" in str(c) for c in cmd):
            return FakeProc('{"language": "zh", "segments": [{"start": 0.0, "end": 1.0, "text": "软件"}]}')
        # opencc subprocess: 模擬 s2twp 將「软件」轉成「軟體」
        return FakeProc("軟體")

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    rows, lang = T._transcribe_one(Path("/x.wav"), 0, 600)
    assert lang == "zh"
    # to_taiwan 應該把簡體「软件」轉成繁體「軟體」
    assert rows[0]["text"] == "軟體"


def test_transcribe_detect_returns_main_language(monkeypatch, tmp_path):
    """守 MUTATE: transcribe_detect 回傳 (rows, detected_main_lang)。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")

    audio = tmp_path / "x.wav"
    audio.write_bytes(b"dummy")
    workdir = tmp_path

    monkeypatch.setattr(T, "_duration_sec", lambda a: 30.0)
    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: False)

    call_langs = []

    class FakeProc:
        returncode = 0
        stderr = ""
        def __init__(self, stdout=""):
            self._stdout = stdout
        @property
        def stdout(self):
            return self._stdout

    def fake_run(cmd, **kwargs):
        # whisper subprocess: argv[6] 是 language
        if "-c" in cmd and any("mlx_whisper" in str(c) for c in cmd):
            call_langs.append(cmd[6])
            return FakeProc('{"language": "zh", "segments": [{"start": 0.0, "end": 1.0, "text": "s"}]}')
        # opencc subprocess: to_taiwan 呼叫
        return FakeProc("s")

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    rows, detected = T.transcribe_detect(audio, workdir, segment_sec=600)
    assert detected == "zh"
    assert len(rows) >= 1


def test_transcribe_detect_user_language_wins(monkeypatch, tmp_path):
    """守 MUTATE: M4_user_lang_ignored。

    使用者明確指定 language 時，detected_main 必須是它，
    不是 whisper 的偵測值（spec-transcribe §5.2，使用者裁定 A1）。
    """
    from youtube_summary import transcribe as T

    audio = tmp_path / "x.wav"
    audio.write_bytes(b"dummy")
    workdir = tmp_path

    monkeypatch.setattr(T, "_duration_sec", lambda a: 30.0)
    # 讓 _transcribe_one 回傳偵測值 "en"（與使用者指定的 "zh" 不同）
    monkeypatch.setattr(
        T,
        "_transcribe_one",
        lambda seg, i, sec, vocab=None, language=None: (
            [{"start": 0.0, "end": 1.0, "text": "hello"}],
            "en",
        ),
    )

    rows, detected = T.transcribe_detect(audio, workdir, language="zh")
    assert len(rows) == 1
    assert detected == "zh", (
        f"使用者指定 zh 時 detected_main 必須是 zh，實際 {detected!r}"
    )


def test_transcribe_wrapper_returns_only_rows(monkeypatch, tmp_path):
    """守 MUTATE: transcribe() 只回 rows，不包含語言。"""
    from youtube_summary import transcribe as T
    monkeypatch.setattr(T, "_mlx_asr_python", lambda: "/usr/bin/python3")

    audio = tmp_path / "x.wav"
    audio.write_bytes(b"dummy")
    workdir = tmp_path

    monkeypatch.setattr(T, "_duration_sec", lambda a: 30.0)
    monkeypatch.setattr(T, "_has_audio_track", lambda p: True)
    monkeypatch.setattr(T, "_is_silent", lambda p: False)

    class FakeProc:
        returncode = 0
        stderr = ""
        def __init__(self, stdout=""):
            self._stdout = stdout

        @property
        def stdout(self):
            return self._stdout

    def fake_run(cmd, **kwargs):
        if "-c" in cmd and any("mlx_whisper" in str(c) for c in cmd):
            return FakeProc('{"language": "zh", "segments": [{"start": 0.0, "end": 1.0, "text": "hi"}]}')
        # opencc subprocess: to_taiwan 呼叫
        return FakeProc("hi")

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    rows = T.transcribe(audio, workdir)
    assert isinstance(rows, list)
    assert len(rows) == 1
    # transcribe 應只回 rows，不是 tuple
    assert not isinstance(rows, tuple)
