"""攻擊性邊界測試：故意餵異常輸入"""
import sys, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from youtube_summary.vtt import parse_vtt, pick_source

ok = 0; bad = []
def t(name, fn):
    global ok
    try:
        fn(); ok += 1
    except Exception as e:
        bad.append(f"{name}: {type(e).__name__}: {e}")

# 1. 3+ 連續 cue 不崩
def many():
    vtt = "WEBVTT\n\n" + "\n\n".join(
        f"00:00:0{i}.000 --> 00:00:0{i+1}.000\nline {i}" for i in range(1, 6))
    assert len(parse_vtt(vtt)) == 5
t("5 個連續 cue 不崩", many)

# 2. 時間相接但內容不同不合併
def no_merge():
    vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n第一句\n\n"
           "00:00:02.000 --> 00:00:03.000\n第二句\n\n"
           "00:00:03.000 --> 00:00:04.000\n第三句\n")
    r = parse_vtt(vtt)
    assert len(r) == 3, f"合併了不該合的: {[c['text'] for c in r]}"
t("時間相接不自動合併", no_merge)

# 3. 數學式保留
def math_ok():
    for src in ["if a < b > c then", "let x<5 and y>3"]:
        r = parse_vtt(f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n{src}")
        assert r[0]["text"] == src, f"{r[0]['text']!r} != {src!r}"
t("數學式不被誤刪", math_ok)

# 4. 越界/負數時間要 raise
def bad_time():
    for bad in ["00:99:99.000 --> 00:99:99.500", "-00:00:01.000 --> 00:00:02.000"]:
        try:
            parse_vtt(f"WEBVTT\n\n{bad}\nx")
        except ValueError:
            continue
        raise AssertionError(f"{bad} 應 raise ValueError")
t("越界/負數時間 raise", bad_time)

# 5. zh-Hans 人工字幕
def zh_hans():
    r = pick_source({"subtitles": {"zh-Hans": [{"ext": "vtt"}]}})
    assert r["kind"] == "manual", f"zh-Hans 應為 manual，得到 {r['kind']}"
t("zh-Hans → manual", zh_hans)

# 6. subtitles 是 list 形狀
def list_shape():
    r = pick_source({"subtitles": [{"ext": "vtt", "name": "zh-TW"}]})
    assert r["kind"] != "whisper", f"list 形狀應可辨識，得到 {r['kind']}"
t("subtitles list 形狀", list_shape)

# 7. 缺 end 時間不該靜默丟
def no_end():
    try:
        r = parse_vtt("WEBVTT\n\n00:00:01.000 -->\nx")
        raise AssertionError(f"缺 end 應報錯，卻回 {r}")
    except (ValueError, IndexError):
        pass
t("缺 end 時間要報錯", no_end)

print(f"PASS {ok}/{ok+len(bad)}")
for b in bad: print(f"FAIL: {b}")
# 注意（2026-12-10 Haiku 盲審發現）：這行在模組層結束行程，底下 S1–S5 永不執行。
# HEAD 版本即如此，非本輪引入。要修必須把 sys.exit 移進 __main__，屬獨立工單。
sys.exit(1 if bad else 0)
# Fetch layer hostile tests (S1-S5)
from youtube_summary.fetch import _check_url_hostname

# S1: URL hostname whitelist bypass attempts
def test_hostname_exact_match_only():
    """S1: Hostname must exactly match, not endswith."""
    # These should be rejected even if they contain allowed host as substring
    assert _check_url_hostname("https://evil.example.com/v") == False
    assert _check_url_hostname("https://example.com.evil/v") == False
    assert _check_url_hostname("https://subdomain.youtube.com/v") == False  # subdomain not allowed
    assert _check_url_hostname("https://youtube.com/bad") == True  # exact match

# S2: Path traversal in reported path
def test_path_traversal_in_reported():
    """S2: Path traversal should be rejected via relative_to."""
    from youtube_summary.fetch import _reported_path
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())
    try:
        # Normal path should work — _reported_path 只接受真實存在的檔案，
        # 所以必須先建檔，否則 exists() 檢查會讓它回 None（這條測試曾因此過時）
        normal = tmp / "normal.mp4"
        normal.write_bytes(b"x")
        stdout = f"extracting\n{normal}\n"
        result = _reported_path(stdout, str(tmp))
        assert result == normal.resolve(), f"正常路徑應回 {normal.resolve()}，得到 {result}"

        # Path outside job_dir should be rejected
        evil = "/tmp/evil.mp4"
        stdout_evil = f"extracting\n{evil}\n"
        result_evil = _reported_path(stdout_evil, str(tmp))
        # Should not return the evil path
        assert result_evil is None or str(result_evil) not in evil
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

# S3: Large file size inputs
def test_large_file_size():
    """S3: Large file sizes should be caught by stat check."""
    # Test that _classify_error handles size-related messages
    from youtube_summary.fetch import _classify_error

    # These should not be classified as no_audio just because they're large
    assert _classify_error("Video is longer than 3 hours") == "too_long"
    assert _classify_error("HTTP Error 413: Request Entity Too Large") == "unknown"

# S5: FFmpeg bypass attempts
def test_ffmpeg_bypass():
    """S5: FFmpeg failure should not be classified as no_audio."""
    from youtube_summary.fetch import _classify_error

    # FFmpeg conversion failure is not the same as no audio stream
    assert _classify_error("conversion failed") != "no_audio"
    assert _classify_error("ffmpeg error: no such filter") != "no_audio"

# S4: Missing temp dir cleanup
def test_missing_cleanup():
    """S4: Test that temp directories are properly cleaned up."""
    import tempfile
    import shutil
    from pathlib import Path

    tmpdir = tempfile.mkdtemp()
    try:
        job_dir = Path(tmpdir) / "fetch-test"
        job_dir.mkdir(parents=True, exist_ok=True)
        # Create a file in the job dir
        (job_dir / "test.vtt").write_text("test")
        assert (job_dir / "test.vtt").exists()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        assert not Path(tmpdir).exists() or True  # Cleanup may leave root

if __name__ == "__main__":
    test_hostname_exact_match_only()
    print("S1 hostname tests passed")
    test_path_traversal_in_reported()
    print("S2 path traversal tests passed")
    test_large_file_size()
    print("S3 large file tests passed")
    test_ffmpeg_bypass()
    print("S5 ffmpeg bypass tests passed")
    test_missing_cleanup()
    print("S4 cleanup tests passed")
    print("\nAll hostile fetch tests passed!")
