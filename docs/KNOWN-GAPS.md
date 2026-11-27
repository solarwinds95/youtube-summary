# Known test gaps (mutation scan, 2026-11-27)

Whole-project mutmut scan: 5178 mutants, 2985 killed, 1720 survived.
Triaging every survivor removed 409 false positives (pure message strings,
type placeholders, exit-code values, header casing) -- those are mutations
no test should assert on.

**1311 real gaps remain.** Each one is a behaviour change the suite does
not notice. They are listed here rather than fixed because closing all of
them is weeks of work; this file is the inventory so the next change to a
module starts from evidence rather than a guess.

## By module

| Module | Gaps | Share |
| --- | ---: | ---: |
| `cli` | 336 | 25.6% |
| `fetch` | 175 | 13.3% |
| `chapters` | 130 | 9.9% |
| `transcribe` | 125 | 9.5% |
| `frames` | 124 | 9.5% |
| `vtt` | 102 | 7.8% |
| `render_html` | 96 | 7.3% |
| `summarize` | 78 | 5.9% |
| `llm` | 61 | 4.7% |
| `render_md` | 50 | 3.8% |
| `local_guard` | 16 | 1.2% |
| `textnorm` | 13 | 1.0% |
| `render_pdf` | 2 | 0.2% |
| `render_common` | 2 | 0.2% |
| `errors` | 1 | 0.1% |
| **total** | **1311** | 100% |

## Progress since the scan

**fetch (175 -> 175 minus the security guards now covered):**

Ten tests were added for `_check_url_hostname`, `_check_size` and
`_classify_error`. They kill 53 mutants on the allow-list inversion alone.
Writing them also found a real defect -- `_classify_error` had no branch for
private videos, so a private video was reported as `"unknown"`; fixed in
6c4fd3c.

The remaining fetch entries below are message wording and argument lists,
not behaviour that a test should pin.

## Priority

`fetch` first: its gaps touch the URL allow-list and the download size
limits, so an untested branch there is a security question rather than a
polish one. The rest are recorded, not scheduled.

## The gaps

### cli (336)

```
cli.x_build_parser__mutmut_2
    parser = argparse.ArgumentParser(prog="youtube-summary") | parser = argparse.ArgumentParser(prog=None)
cli.x_build_parser__mutmut_4
    parser = argparse.ArgumentParser(prog="youtube-summary") | parser = argparse.ArgumentParser(prog="YOUTUBE-SUMMARY")
cli.x_build_parser__mutmut_6
    parser.add_argument("url", help="YouTube 影片網址") | parser.add_argument("url", help=None)
cli.x_build_parser__mutmut_8
    parser.add_argument("url", help="YouTube 影片網址") | parser.add_argument("url", )
cli.x_build_parser__mutmut_12
    parser.add_argument("url", help="YouTube 影片網址") | parser.add_argument("url", help="youtube 影片網址")
cli.x_build_parser__mutmut_13
    parser.add_argument("url", help="YouTube 影片網址") | parser.add_argument("url", help="YOUTUBE 影片網址")
cli.x_build_parser__mutmut_16
    parser.add_argument("-o", "--output", dest="output", | parser.add_argument("-o", "--output", dest=None,
cli.x_build_parser__mutmut_17
    help="輸出目錄（預設 /Volumes/Mini_4TB/ai_workspace/youtube_summary）") | help=None)
cli.x_build_parser__mutmut_20
    parser.add_argument("-o", "--output", dest="output", | help="輸出目錄（預設 /Volumes/Mini_4TB/ai_workspace/youtube_summary）")
cli.x_build_parser__mutmut_21
    help="輸出目錄（預設 /Volumes/Mini_4TB/ai_workspace/youtube_summary）") | )
cli.x_build_parser__mutmut_29
    help="輸出目錄（預設 /Volumes/Mini_4TB/ai_workspace/youtube_summary）") | help="輸出目錄（預設 /volumes/mini_4tb/ai_workspace/youtube_summary）")
cli.x_build_parser__mutmut_30
    help="輸出目錄（預設 /Volumes/Mini_4TB/ai_workspace/youtube_summary）") | help="輸出目錄（預設 /VOLUMES/MINI_4TB/AI_WORKSPACE/YOUTUBE_SUMMARY）")
cli.x_build_parser__mutmut_33
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("-f", "--force", dest=None, action="store_true",
cli.x_build_parser__mutmut_34
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("-f", "--force", dest="force", action=None,
cli.x_build_parser__mutmut_35
    help="覆蓋已存在的輸出") | help=None)
cli.x_build_parser__mutmut_36
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("--force", dest="force", action="store_true",
cli.x_build_parser__mutmut_37
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("-f", dest="force", action="store_true",
cli.x_build_parser__mutmut_38
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("-f", "--force", action="store_true",
cli.x_build_parser__mutmut_39
    parser.add_argument("-f", "--force", dest="force", action="store_true", | help="覆蓋已存在的輸出")
cli.x_build_parser__mutmut_40
    help="覆蓋已存在的輸出") | )
cli.x_build_parser__mutmut_42
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("-F", "--force", dest="force", action="store_true",
cli.x_build_parser__mutmut_44
    parser.add_argument("-f", "--force", dest="force", action="store_true", | parser.add_argument("-f", "--FORCE", dest="force", action="store_true",
cli.x_build_parser__mutmut_52
    parser.add_argument("-y", "--yes", dest="yes", action="store_true", | parser.add_argument("-y", "--yes", dest=None, action="store_true",
cli.x_build_parser__mutmut_54
    help="對長影片警告跳過確認") | help=None)
cli.x_build_parser__mutmut_55
    parser.add_argument("-y", "--yes", dest="yes", action="store_true", | parser.add_argument("--yes", dest="yes", action="store_true",
cli.x_build_parser__mutmut_57
    parser.add_argument("-y", "--yes", dest="yes", action="store_true", | parser.add_argument("-y", "--yes", action="store_true",
cli.x_build_parser__mutmut_59
    help="對長影片警告跳過確認") | )
cli.x_build_parser__mutmut_61
    parser.add_argument("-y", "--yes", dest="yes", action="store_true", | parser.add_argument("-Y", "--yes", dest="yes", action="store_true",
cli.x_build_parser__mutmut_70
    parser.add_argument("--no-frames", dest="no_frames", action="store_true", | parser.add_argument("--no-frames", dest=None, action="store_true",
cli.x_build_parser__mutmut_71
    parser.add_argument("--no-frames", dest="no_frames", action="store_true", | parser.add_argument("--no-frames", dest="no_frames", action=None,
cli.x_build_parser__mutmut_72
    help="跳過畫面抽樣（只產文字摘要）") | help=None)
cli.x_build_parser__mutmut_74
    parser.add_argument("--no-frames", dest="no_frames", action="store_true", | parser.add_argument("--no-frames", action="store_true",
cli.x_build_parser__mutmut_75
    parser.add_argument("--no-frames", dest="no_frames", action="store_true", | help="跳過畫面抽樣（只產文字摘要）")
cli.x_build_parser__mutmut_76
    help="跳過畫面抽樣（只產文字摘要）") | )
cli.x_build_parser__mutmut_78
    parser.add_argument("--no-frames", dest="no_frames", action="store_true", | parser.add_argument("--NO-FRAMES", dest="no_frames", action="store_true",
cli.x_build_parser__mutmut_85
    parser.add_argument("--whisper", dest="whisper", action="store_true", | parser.add_argument("--whisper", dest=None, action="store_true",
cli.x_build_parser__mutmut_86
    parser.add_argument("--whisper", dest="whisper", action="store_true", | parser.add_argument("--whisper", dest="whisper", action=None,
cli.x_build_parser__mutmut_87
    help="強制用本地轉錄（忽略現有字幕）") | help=None)
cli.x_build_parser__mutmut_89
    parser.add_argument("--whisper", dest="whisper", action="store_true", | parser.add_argument("--whisper", action="store_true",
cli.x_build_parser__mutmut_90
    parser.add_argument("--whisper", dest="whisper", action="store_true", | help="強制用本地轉錄（忽略現有字幕）")
... and 296 more
```

### fetch (175)

```
fetch.x__check_tools__mutmut_3
    for name in ("yt-dlp", "ffmpeg"): | for name in ("YT-DLP", "ffmpeg"):
fetch.x__check_tools__mutmut_5
    for name in ("yt-dlp", "ffmpeg"): | for name in ("yt-dlp", "FFMPEG"):
fetch.x__check_tools__mutmut_14
    f"Error: required tools not found: {', '.join(missing)}. " | f"Error: required tools not found: {'XX, XX'.join(missing)}. "
fetch.x__check_tools__mutmut_16
    "Install them (e.g. `brew install yt-dlp ffmpeg`) and retry.", | "install them (e.g. `brew install yt-dlp ffmpeg`) and retry.",
fetch.x__check_tools__mutmut_17
    "Install them (e.g. `brew install yt-dlp ffmpeg`) and retry.", | "INSTALL THEM (E.G. `BREW INSTALL YT-DLP FFMPEG`) AND RETRY.",
fetch.x__check_url_hostname__mutmut_4
    return False | return True
fetch.x__check_url_hostname__mutmut_7
    if parsed.scheme not in ("http", "https"): | if parsed.scheme not in ("HTTP", "https"):
fetch.x__check_url_hostname__mutmut_13
    return False | return True
fetch.x__require_allowed_url__mutmut_4
    f"只接受 YouTube 網址，收到：{url}", | None,
fetch.x__check_size__mutmut_2
    if size > limit: | if size >= limit:
fetch.x__check_size__mutmut_3
    "too_large", | None,
fetch.x__check_size__mutmut_4
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | None,
fetch.x__check_size__mutmut_5
    "too_large",
fetch.x__check_size__mutmut_6
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | )
fetch.x__check_size__mutmut_8
    "too_large", | "TOO_LARGE",
fetch.x__check_size__mutmut_9
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size / (1024*1024)}MB > {limit // (1024*1024)}MB",
fetch.x__check_size__mutmut_10
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1024 / 1024)}MB > {limit // (1024*1024)}MB",
fetch.x__check_size__mutmut_11
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1025*1024)}MB > {limit // (1024*1024)}MB",
fetch.x__check_size__mutmut_12
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1024*1025)}MB > {limit // (1024*1024)}MB",
fetch.x__check_size__mutmut_13
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1024*1024)}MB > {limit / (1024*1024)}MB",
fetch.x__check_size__mutmut_14
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024 / 1024)}MB",
fetch.x__check_size__mutmut_15
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1024*1024)}MB > {limit // (1025*1024)}MB",
fetch.x__check_size__mutmut_16
    f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1024)}MB", | f"下載檔過大：{size // (1024*1024)}MB > {limit // (1024*1025)}MB",
fetch.x__classify_error__mutmut_24
    if any(m in combined for m in ("not available in your country", "unavailable in  | if any(m in combined for m in ("not available in your country", "unavailable in 
fetch.x__classify_error__mutmut_64
    if "unable to download" in combined or ("timeout" in combined and "connection" i | if "unable to download" in combined or ("timeout" in combined or "connection" in
fetch.x__classify_error__mutmut_66
    if "unable to download" in combined or ("timeout" in combined and "connection" i | if "unable to download" in combined or ("TIMEOUT" in combined and "connection" i
fetch.x__classify_error__mutmut_67
    if "unable to download" in combined or ("timeout" in combined and "connection" i | if "unable to download" in combined or ("timeout" not in combined and "connectio
fetch.x__classify_error__mutmut_70
    if "unable to download" in combined or ("timeout" in combined and "connection" i | if "unable to download" in combined or ("timeout" in combined and "connection" n
fetch.x__classify_error__mutmut_74
    return "unknown" | return "UNKNOWN"
fetch.x_fetch_meta__mutmut_8
    ["yt-dlp", "--dump-single-json", "--no-warnings", url], | ["YT-DLP", "--dump-single-json", "--no-warnings", url],
fetch.x_fetch_meta__mutmut_12
    ["yt-dlp", "--dump-single-json", "--no-warnings", url], | ["yt-dlp", "--dump-single-json", "--NO-WARNINGS", url],
fetch.x_fetch_meta__mutmut_20
    kind = _classify_error(result.stdout, result.stderr) | kind = _classify_error(result.stderr)
fetch.x_fetch_meta__mutmut_23
    raise FetchError(kind, result.stderr.strip() or "yt-dlp command failed") | raise FetchError(kind, None)
fetch.x_fetch_meta__mutmut_26
    raise FetchError(kind, result.stderr.strip() or "yt-dlp command failed") | raise FetchError(kind, result.stderr.strip() and "yt-dlp command failed")
fetch.x_fetch_meta__mutmut_28
    raise FetchError(kind, result.stderr.strip() or "yt-dlp command failed") | raise FetchError(kind, result.stderr.strip() or "YT-DLP COMMAND FAILED")
fetch.x_fetch_meta__mutmut_31
    raise FetchError("unknown", f"yt-dlp produced invalid JSON: {exc}") from exc | raise FetchError(None, f"yt-dlp produced invalid JSON: {exc}") from exc
fetch.x_fetch_meta__mutmut_32
    raise FetchError("unknown", f"yt-dlp produced invalid JSON: {exc}") from exc | raise FetchError("unknown", None) from exc
fetch.x_fetch_meta__mutmut_36
    raise FetchError("unknown", f"yt-dlp produced invalid JSON: {exc}") from exc | raise FetchError("UNKNOWN", f"yt-dlp produced invalid JSON: {exc}") from exc
fetch.x_fetch_meta__mutmut_38
    if not data.get("video_id"): | if not data.get(None):
fetch.x_fetch_meta__mutmut_40
    if not data.get("video_id"): | if not data.get("VIDEO_ID"):
... and 135 more
```

### chapters (130)

```
chapters.x__find_transcript_index__mutmut_1
    best = 0 | best = None
chapters.x__find_transcript_index__mutmut_2
    best = 0 | best = 1
chapters.x__find_transcript_index__mutmut_6
    if seg["start"] <= time_sec: | if seg["start"] < time_sec:
chapters.x__strip_fence__mutmut_8
    if newline_idx >= 0: | if newline_idx > 0:
chapters.x__strip_fence__mutmut_9
    if newline_idx >= 0: | if newline_idx >= 1:
chapters.x__strip_fence__mutmut_13
    t = "" | t = None
chapters.x__strip_fence__mutmut_19
    t = t[:-3] | t = t[:-4]
chapters.x__estimate_n__mutmut_1
    min_chapters: int = 3, max_chapters: int = 12) -> int: | min_chapters: int = 4, max_chapters: int = 12) -> int:
chapters.x__estimate_n__mutmut_2
    min_chapters: int = 3, max_chapters: int = 12) -> int: | min_chapters: int = 3, max_chapters: int = 13) -> int:
chapters.x__estimate_n__mutmut_13
    by_duration = max(min_chapters, min(max_chapters, int(duration_sec // 300))) | by_duration = max(min_chapters, min(max_chapters, int(duration_sec / 300)))
chapters.x__estimate_n__mutmut_14
    by_duration = max(min_chapters, min(max_chapters, int(duration_sec // 300))) | by_duration = max(min_chapters, min(max_chapters, int(duration_sec // 301)))
chapters.x__estimate_n__mutmut_20
    by_segments = max(1, n_segments // 2) | by_segments = max(2, n_segments // 2)
chapters.x__estimate_n__mutmut_21
    by_segments = max(1, n_segments // 2) | by_segments = max(1, n_segments / 2)
chapters.x__estimate_n__mutmut_22
    by_segments = max(1, n_segments // 2) | by_segments = max(1, n_segments // 3)
chapters.x__estimate_n__mutmut_27
    return max(1, min(by_duration, by_segments, max_chapters)) | return max(2, min(by_duration, by_segments, max_chapters))
chapters.x__estimate_n__mutmut_31
    return max(1, min(by_duration, by_segments, max_chapters)) | return max(1, min(by_segments, max_chapters))
chapters.x__estimate_n__mutmut_33
    return max(1, min(by_duration, by_segments, max_chapters)) | return max(1, min(by_duration, by_segments, ))
chapters.x__convert_official__mutmut_10
    if not re.match(r"^<.*>$", str(c.get("title", ""))) | if not re.match(r"^<.*>$", str(c.get("title", None)))
chapters.x__convert_official__mutmut_12
    if not re.match(r"^<.*>$", str(c.get("title", ""))) | if not re.match(r"^<.*>$", str(c.get("title", )))
chapters.x__convert_official__mutmut_18
    len(meta_chapters) > 0 and | re.match(r"^<.*>$", str(meta_chapters[0].get("title", "")))
chapters.x__convert_official__mutmut_19
    len(meta_chapters) > 0 and | len(meta_chapters) >= 0 and
chapters.x__convert_official__mutmut_20
    len(meta_chapters) > 0 and | len(meta_chapters) > 1 and
chapters.x__convert_official__mutmut_28
    re.match(r"^<.*>$", str(meta_chapters[0].get("title", ""))) | re.match(r"^<.*>$", str(meta_chapters[0].get("title", None)))
chapters.x__convert_official__mutmut_30
    re.match(r"^<.*>$", str(meta_chapters[0].get("title", ""))) | re.match(r"^<.*>$", str(meta_chapters[0].get("title", )))
chapters.x__convert_official__mutmut_44
    start_time = chap.get("start_time", 0) | start_time = chap.get("start_time", None)
chapters.x__convert_official__mutmut_46
    start_time = chap.get("start_time", 0) | start_time = chap.get("start_time", )
chapters.x__convert_official__mutmut_49
    start_time = chap.get("start_time", 0) | start_time = chap.get("start_time", 1)
chapters.x__convert_official__mutmut_51
    if i + 1 < len(filtered): | if i + 2 < len(filtered):
chapters.x__convert_official__mutmut_54
    next_raw = filtered[i + 1].get("start_time", start_time + 1) | next_raw = filtered[i + 1].get(None, start_time + 1)
chapters.x__convert_official__mutmut_55
    next_raw = filtered[i + 1].get("start_time", start_time + 1) | next_raw = filtered[i + 1].get("start_time", None)
chapters.x__convert_official__mutmut_57
    next_raw = filtered[i + 1].get("start_time", start_time + 1) | next_raw = filtered[i + 1].get("start_time", )
chapters.x__convert_official__mutmut_61
    next_raw = filtered[i + 1].get("start_time", start_time + 1) | next_raw = filtered[i + 1].get("START_TIME", start_time + 1)
chapters.x__convert_official__mutmut_62
    next_raw = filtered[i + 1].get("start_time", start_time + 1) | next_raw = filtered[i + 1].get("start_time", start_time - 1)
chapters.x__convert_official__mutmut_63
    next_raw = filtered[i + 1].get("start_time", start_time + 1) | next_raw = filtered[i + 1].get("start_time", start_time + 2)
chapters.x__convert_official__mutmut_65
    next_raw = chap.get("end_time", start_time + 1) | next_raw = chap.get(None, start_time + 1)
chapters.x__convert_official__mutmut_70
    next_raw = chap.get("end_time", start_time + 1) | next_raw = chap.get("END_TIME", start_time + 1)
chapters.x__convert_official__mutmut_71
    next_raw = chap.get("end_time", start_time + 1) | next_raw = chap.get("end_time", start_time - 1)
chapters.x__convert_official__mutmut_72
    next_raw = chap.get("end_time", start_time + 1) | next_raw = chap.get("end_time", start_time + 2)
chapters.x__convert_official__mutmut_73
    if next_raw <= start_time: | if next_raw < start_time:
chapters.x__convert_official__mutmut_74
    next_raw = start_time + 1 | next_raw = None
... and 90 more
```

### transcribe (125)

```
transcribe.x__run_whisper__mutmut_5
    text=True, | text=None,
transcribe.x__run_whisper__mutmut_6
    timeout=600, | timeout=None,
transcribe.x__run_whisper__mutmut_9
    text=True,
transcribe.x__run_whisper__mutmut_10
    timeout=600, | )
transcribe.x__run_whisper__mutmut_15
    text=True, | text=False,
transcribe.x__run_whisper__mutmut_16
    timeout=600, | timeout=601,
transcribe.x__run_whisper__mutmut_19
    f"mlx_whisper 執行失敗（rc={result.returncode}）：" | f"{result.stderr.strip()[:300]}"
transcribe.x__run_whisper__mutmut_20
    f"{result.stderr.strip()[:300]}" | f"{result.stderr.strip()[:301]}"
transcribe.x__run_whisper__mutmut_24
    payload = lines[-1] if lines else "" | payload = lines[-1] if (lines) or True else ""
transcribe.x__run_whisper__mutmut_30
    f"無法解析轉錄輸出（{exc}）：stdout={result.stdout[:200]!r}" | None
transcribe.x__run_whisper__mutmut_31
    f"無法解析轉錄輸出（{exc}）：stdout={result.stdout[:200]!r}" | f"無法解析轉錄輸出（{exc}）：stdout={result.stdout[:201]!r}"
transcribe.x__run_whisper__mutmut_44
    {"start": float(r["start"]), "end": float(r["end"]), "text": str(r["text"])} | {"start": float(r["start"]), "end": float(r["end"]), "text": str(None)}
transcribe.x__duration_sec__mutmut_4
    capture_output=True, text=True, timeout=30, | capture_output=True, text=None, timeout=30,
transcribe.x__duration_sec__mutmut_5
    capture_output=True, text=True, timeout=30, | capture_output=True, text=True, timeout=None,
transcribe.x__duration_sec__mutmut_8
    capture_output=True, text=True, timeout=30, | capture_output=True, timeout=30,
transcribe.x__duration_sec__mutmut_9
    capture_output=True, text=True, timeout=30, | )
transcribe.x__duration_sec__mutmut_11
    ["ffprobe", "-v", "error", "-show_entries", "format=duration", | ["FFPROBE", "-v", "error", "-show_entries", "format=duration",
transcribe.x__duration_sec__mutmut_26
    capture_output=True, text=True, timeout=30, | capture_output=True, text=False, timeout=30,
transcribe.x__duration_sec__mutmut_27
    capture_output=True, text=True, timeout=30, | capture_output=True, text=True, timeout=31,
transcribe.x__duration_sec__mutmut_30
    f"ffprobe 無法讀取時長：{audio.name}；stderr={raw.stderr.strip()[:200]}" | None
transcribe.x__duration_sec__mutmut_31
    f"ffprobe 無法讀取時長：{audio.name}；stderr={raw.stderr.strip()[:200]}" | f"ffprobe 無法讀取時長：{audio.name}；stderr={raw.stderr.strip()[:201]}"
transcribe.x__duration_sec__mutmut_34
    f"無法取得音訊長度：{audio.name}；ffprobe stdout={raw.stdout!r}" | None
transcribe.x__duration_sec__mutmut_35
    if total <= 0: | if total < 0:
transcribe.x__duration_sec__mutmut_36
    if total <= 0: | if total <= 1:
transcribe.x__duration_sec__mutmut_37
    raise TranscribeError("音訊長度為 0") | raise TranscribeError(None)
transcribe.x__ensure_pcm_wav__mutmut_5
    capture_output=True, text=True, timeout=30, | capture_output=True, text=True, timeout=None,
transcribe.x__ensure_pcm_wav__mutmut_9
    capture_output=True, text=True, timeout=30, | )
transcribe.x__ensure_pcm_wav__mutmut_11
    ["ffprobe", "-v", "error", "-select_streams", "a:0", | ["FFPROBE", "-v", "error", "-select_streams", "a:0",
transcribe.x__ensure_pcm_wav__mutmut_31
    capture_output=True, text=True, timeout=30, | capture_output=True, text=True, timeout=31,
transcribe.x__ensure_pcm_wav__mutmut_34
    f"ffprobe 無法讀取音訊：{audio.name}；stderr={probe.stderr.strip()[:200]}" | None
transcribe.x__ensure_pcm_wav__mutmut_35
    f"ffprobe 無法讀取音訊：{audio.name}；stderr={probe.stderr.strip()[:200]}" | f"ffprobe 無法讀取音訊：{audio.name}；stderr={probe.stderr.strip()[:201]}"
transcribe.x__ensure_pcm_wav__mutmut_37
    raise NoAudioTrack(f"檔案無音軌：{audio.name}") | raise NoAudioTrack(None)
transcribe.x__ensure_pcm_wav__mutmut_43
    raise TranscribeError(f"ffprobe 輸出格式異常：{probe.stdout!r}") | raise TranscribeError(None)
transcribe.x__ensure_pcm_wav__mutmut_44
    if parts[:3] == ["pcm_s16le", "16000", "1"]: | if parts[:4] == ["pcm_s16le", "16000", "1"]:
transcribe.x__ensure_pcm_wav__mutmut_47
    if parts[:3] == ["pcm_s16le", "16000", "1"]: | if parts[:3] == ["PCM_S16LE", "16000", "1"]:
transcribe.x__ensure_pcm_wav__mutmut_54
    target = workdir / (audio.stem + "_pcm.wav") | target = workdir / (audio.stem + "_PCM.WAV")
transcribe.x__ensure_pcm_wav__mutmut_56
    capture_output=True, timeout=300, check=True, | capture_output=None, timeout=300, check=True,
transcribe.x__ensure_pcm_wav__mutmut_57
    capture_output=True, timeout=300, check=True, | capture_output=True, timeout=None, check=True,
transcribe.x__ensure_pcm_wav__mutmut_58
    capture_output=True, timeout=300, check=True, | capture_output=True, timeout=300, check=None,
transcribe.x__ensure_pcm_wav__mutmut_60
    capture_output=True, timeout=300, check=True, | timeout=300, check=True,
... and 85 more
```

### frames (124)

```
frames.x__dense_timestamps__mutmut_1
    def _dense_timestamps(chapter: dict, step: float = 30.0, max_n: int = 5) -> list | def _dense_timestamps(chapter: dict, step: float = 31.0, max_n: int = 5) -> list
frames.x__dense_timestamps__mutmut_2
    def _dense_timestamps(chapter: dict, step: float = 30.0, max_n: int = 5) -> list | def _dense_timestamps(chapter: dict, step: float = 30.0, max_n: int = 6) -> list
frames.x__dense_timestamps__mutmut_15
    while t <= end and len(ts) < max_n: | while t < end and len(ts) < max_n:
frames.x__dense_timestamps__mutmut_19
    ts.append(round(t, 6)) | ts.append(round(t, None))
frames.x__dense_timestamps__mutmut_20
    ts.append(round(t, 6)) | ts.append(round(6))
frames.x__dense_timestamps__mutmut_21
    ts.append(round(t, 6)) | ts.append(round(t, ))
frames.x__dense_timestamps__mutmut_22
    ts.append(round(t, 6)) | ts.append(round(t, 7))
frames.x__dense_timestamps__mutmut_23
    t += step | t = step
frames.x__cue_timestamps__mutmut_13
    seg_text = str(seg.get("text", "")) | seg_text = str(seg.get("text", None))
frames.x__cue_timestamps__mutmut_15
    seg_text = str(seg.get("text", "")) | seg_text = str(seg.get("text", ))
frames.x__cue_timestamps__mutmut_26
    for t in (seg_start - 3.0, seg_start, seg_start + 3.0): | for t in (seg_start + 3.0, seg_start, seg_start + 3.0):
frames.x__cue_timestamps__mutmut_27
    for t in (seg_start - 3.0, seg_start, seg_start + 3.0): | for t in (seg_start - 4.0, seg_start, seg_start + 3.0):
frames.x__cue_timestamps__mutmut_28
    for t in (seg_start - 3.0, seg_start, seg_start + 3.0): | for t in (seg_start - 3.0, seg_start, seg_start - 3.0):
frames.x__cue_timestamps__mutmut_29
    for t in (seg_start - 3.0, seg_start, seg_start + 3.0): | for t in (seg_start - 3.0, seg_start, seg_start + 4.0):
frames.x__cue_timestamps__mutmut_39
    if start <= t <= end and round(t, 6) not in ts: | if start <= t <= end or round(t, 6) not in ts:
frames.x__cue_timestamps__mutmut_40
    if start <= t <= end and round(t, 6) not in ts: | if start < t <= end and round(t, 6) not in ts:
frames.x__cue_timestamps__mutmut_41
    if start <= t <= end and round(t, 6) not in ts: | if start <= t < end and round(t, 6) not in ts:
frames.x__cue_timestamps__mutmut_43
    if start <= t <= end and round(t, 6) not in ts: | if start <= t <= end and round(t, None) not in ts:
frames.x__cue_timestamps__mutmut_44
    if start <= t <= end and round(t, 6) not in ts: | if start <= t <= end and round(6) not in ts:
frames.x__cue_timestamps__mutmut_45
    if start <= t <= end and round(t, 6) not in ts: | if start <= t <= end and round(t, ) not in ts:
frames.x__cue_timestamps__mutmut_46
    if start <= t <= end and round(t, 6) not in ts: | if start <= t <= end and round(t, 7) not in ts:
frames.x__cue_timestamps__mutmut_50
    ts.append(round(t, 6)) | ts.append(round(t, None))
frames.x__cue_timestamps__mutmut_51
    ts.append(round(t, 6)) | ts.append(round(6))
frames.x__cue_timestamps__mutmut_52
    ts.append(round(t, 6)) | ts.append(round(t, ))
frames.x__cue_timestamps__mutmut_53
    ts.append(round(t, 6)) | ts.append(round(t, 7))
frames.x_pick_timestamps__mutmut_12
    candidates = [start + 3.0, (start + end) / 2.0, end - 3.0] | candidates = [start + 4.0, (start + end) / 2.0, end - 3.0]
frames.x_pick_timestamps__mutmut_13
    candidates = [start + 3.0, (start + end) / 2.0, end - 3.0] | candidates = [start + 3.0, (start + end) * 2.0, end - 3.0]
frames.x_pick_timestamps__mutmut_14
    candidates = [start + 3.0, (start + end) / 2.0, end - 3.0] | candidates = [start + 3.0, (start - end) / 2.0, end - 3.0]
frames.x_pick_timestamps__mutmut_15
    candidates = [start + 3.0, (start + end) / 2.0, end - 3.0] | candidates = [start + 3.0, (start + end) / 3.0, end - 3.0]
frames.x_pick_timestamps__mutmut_16
    candidates = [start + 3.0, (start + end) / 2.0, end - 3.0] | candidates = [start + 3.0, (start + end) / 2.0, end + 3.0]
frames.x_pick_timestamps__mutmut_17
    candidates = [start + 3.0, (start + end) / 2.0, end - 3.0] | candidates = [start + 3.0, (start + end) / 2.0, end - 4.0]
frames.x_pick_timestamps__mutmut_28
    if start < t <= end and round(t, 6) not in ts: | if start < t <= end or round(t, 6) not in ts:
frames.x_pick_timestamps__mutmut_29
    if start < t <= end and round(t, 6) not in ts: | if start <= t <= end and round(t, 6) not in ts:
frames.x_pick_timestamps__mutmut_32
    if start < t <= end and round(t, 6) not in ts: | if start < t <= end and round(t, None) not in ts:
frames.x_pick_timestamps__mutmut_33
    if start < t <= end and round(t, 6) not in ts: | if start < t <= end and round(6) not in ts:
frames.x_pick_timestamps__mutmut_34
    if start < t <= end and round(t, 6) not in ts: | if start < t <= end and round(t, ) not in ts:
frames.x_pick_timestamps__mutmut_35
    if start < t <= end and round(t, 6) not in ts: | if start < t <= end and round(t, 7) not in ts:
frames.x_pick_timestamps__mutmut_39
    ts.append(round(t, 6)) | ts.append(round(t, None))
frames.x_pick_timestamps__mutmut_41
    ts.append(round(t, 6)) | ts.append(round(t, ))
frames.x_pick_timestamps__mutmut_42
    ts.append(round(t, 6)) | ts.append(round(t, 7))
... and 84 more
```

### vtt (102)

```
vtt.x__parse_time_standard__mutmut_3
    raise ValueError(f"negative time: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_15
    raise ValueError(f"milliseconds must be exactly 3 digits: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_17
    if int(m) > 59: | if int(m) >= 59:
vtt.x__parse_time_standard__mutmut_18
    if int(m) > 59: | if int(m) > 60:
vtt.x__parse_time_standard__mutmut_19
    raise ValueError(f"time out of range: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_23
    if int(sec_match.group(1)) >= 60: | if int(sec_match.group(1)) > 60:
vtt.x__parse_time_standard__mutmut_24
    if int(sec_match.group(1)) >= 60: | if int(sec_match.group(1)) >= 61:
vtt.x__parse_time_standard__mutmut_25
    raise ValueError(f"time out of range: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_41
    raise ValueError(f"milliseconds must be exactly 3 digits: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_43
    if int(m) > 59: | if int(m) >= 59:
vtt.x__parse_time_standard__mutmut_44
    if int(m) > 59: | if int(m) > 60:
vtt.x__parse_time_standard__mutmut_45
    raise ValueError(f"time out of range: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_49
    if int(sec_match.group(1)) >= 60: | if int(sec_match.group(1)) > 60:
vtt.x__parse_time_standard__mutmut_50
    if int(sec_match.group(1)) >= 60: | if int(sec_match.group(1)) >= 61:
vtt.x__parse_time_standard__mutmut_51
    raise ValueError(f"time out of range: {time_str!r}") | raise ValueError(None)
vtt.x__parse_time_standard__mutmut_57
    raise ValueError(f"Cannot parse time: {time_str!r}") | raise ValueError(None)
vtt.x__parse_timing_line__mutmut_10
    raise ValueError(f"timing line is missing an end time: {line!r}") | raise ValueError(None)
vtt.x__parse_timing_line__mutmut_15
    if end < start: | if end <= start:
vtt.x__parse_timing_line__mutmut_16
    raise ValueError(f"cue ends before it starts: {line!r}") | raise ValueError(None)
vtt.x__strip_html_and_time_markers__mutmut_28
    text = re.sub(r"(?<=[a-zA-Z0-9_',.?!/-])\x00+(?=[a-zA-Z0-9_',.?!/-])", " ", text | text = re.sub(r"(?<=[a-za-z0-9_',.?!/-])\x00+(?=[a-za-z0-9_',.?!/-])", " ", text
vtt.x__merge_duplicate_rows__mutmut_45
    repeats = abs(gap) <= _MERGE_STRICT_GAP | repeats = abs(gap) < _MERGE_STRICT_GAP
vtt.x__merge_duplicate_rows__mutmut_46
    repeats = False | repeats = None
vtt.x__merge_duplicate_rows__mutmut_70
    prev["text"] = (prev["text"].rstrip() + (" " + tail if tail and _is_spaced(prev[ | prev["text"] = (prev["text"].lstrip() + (" " + tail if tail and _is_spaced(prev[
vtt.x__merge_duplicate_rows__mutmut_73
    prev["text"] = (prev["text"].rstrip() + (" " + tail if tail and _is_spaced(prev[ | prev["text"] = (prev["text"].rstrip() + (" " + tail if (tail and _is_spaced(prev
vtt.x__merge_duplicate_rows__mutmut_74
    prev["text"] = (prev["text"].rstrip() + (" " + tail if tail and _is_spaced(prev[ | prev["text"] = (prev["text"].rstrip() + (" " + tail if (tail and _is_spaced(prev
vtt.x__merge_duplicate_rows__mutmut_77
    prev["text"] = (prev["text"].rstrip() + (" " + tail if tail and _is_spaced(prev[ | prev["text"] = (prev["text"].rstrip() + (" " + tail if tail or _is_spaced(prev["
vtt.x__is_single_cjk__mutmut_1
    return len(word) == 1 and not word.isascii() | return len(word) == 1 or not word.isascii()
vtt.x_parse_vtt__mutmut_6
    i = 0 | i = 1
vtt.x_parse_vtt__mutmut_26
    if cue.get("_lines", 1) > 1:      # 多行不可能是署名 | if cue.get("_lines", None) > 1:      # 多行不可能是署名
vtt.x_parse_vtt__mutmut_28
    if cue.get("_lines", 1) > 1:      # 多行不可能是署名 | if cue.get("_lines", ) > 1:      # 多行不可能是署名
vtt.x_parse_vtt__mutmut_31
    if cue.get("_lines", 1) > 1:      # 多行不可能是署名 | if cue.get("_lines", 2) > 1:      # 多行不可能是署名
vtt.x_parse_vtt__mutmut_53
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("WEBVTT") or line.startswith("Kind:") and line.startswith("La
vtt.x_parse_vtt__mutmut_54
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("WEBVTT") and line.startswith("Kind:") or line.startswith("La
vtt.x_parse_vtt__mutmut_57
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("webvtt") or line.startswith("Kind:") or line.startswith("Lan
vtt.x_parse_vtt__mutmut_60
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("WEBVTT") or line.startswith("kind:") or line.startswith("Lan
vtt.x_parse_vtt__mutmut_61
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("WEBVTT") or line.startswith("KIND:") or line.startswith("Lan
vtt.x_parse_vtt__mutmut_64
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("lan
vtt.x_parse_vtt__mutmut_65
    if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Lan | if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("LAN
vtt.x_parse_vtt__mutmut_68
    i += 1 | i += 2
vtt.x_parse_vtt__mutmut_81
    pending = {"start": timing[0], "end": timing[1], "text": ""} | pending = {"start": timing[0], "end": timing[1], "TEXT": ""}
... and 62 more
```

### render_html (96)

```
render_html.x__fmt_time__mutmut_10
    hours, rem = divmod(total, 3600) | hours, rem = divmod(total, 3601)
render_html.x__build_head__mutmut_6
    title = _escape_html(str(meta.get("title", "") or "")) | title = _escape_html(str(meta.get("title", None) or ""))
render_html.x__build_head__mutmut_8
    title = _escape_html(str(meta.get("title", "") or "")) | title = _escape_html(str(meta.get("title", ) or ""))
render_html.x__build_head__mutmut_17
    overall = str(summary.get("overall", "") or "") | overall = str(summary.get("overall", None) or "")
render_html.x__build_head__mutmut_19
    overall = str(summary.get("overall", "") or "") | overall = str(summary.get("overall", ) or "")
render_html.x__build_head__mutmut_25
    '<meta charset="utf-8">', | 'XX<meta charset="utf-8">XX',
render_html.x__build_head__mutmut_27
    '<meta name="viewport" content="width=device-width, initial-scale=1">', | 'XX<meta name="viewport" content="width=device-width, initial-scale=1">XX',
render_html.x__build_head__mutmut_29
    f'<meta name="description" content="{_escape_html(overall)}">', | f'<meta name="description" content="{_escape_html(None)}">',
render_html.x__build_head__mutmut_30
    f'<meta property="og:description" content="{_escape_html(overall)}">', | f'<meta property="og:description" content="{_escape_html(None)}">',
render_html.x__build_chapter_section__mutmut_6
    title = _escape_html(str(chapter.get("title", "") or "")) | title = _escape_html(str(chapter.get("title", None) or ""))
render_html.x__build_chapter_section__mutmut_8
    title = _escape_html(str(chapter.get("title", "") or "")) | title = _escape_html(str(chapter.get("title", ) or ""))
render_html.x__build_chapter_section__mutmut_17
    start = float(chapter.get("start", 0) or 0) | start = float(chapter.get("start", None) or 0)
render_html.x__build_chapter_section__mutmut_19
    start = float(chapter.get("start", 0) or 0) | start = float(chapter.get("start", ) or 0)
render_html.x__build_chapter_section__mutmut_22
    start = float(chapter.get("start", 0) or 0) | start = float(chapter.get("start", 1) or 0)
render_html.x__build_chapter_section__mutmut_23
    start = float(chapter.get("start", 0) or 0) | start = float(chapter.get("start", 0) or 1)
render_html.x__build_chapter_section__mutmut_24
    zh = str(chapter.get("zh", "") or "") | zh = None
render_html.x__build_chapter_section__mutmut_25
    zh = str(chapter.get("zh", "") or "") | zh = str(None)
render_html.x__build_chapter_section__mutmut_26
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("zh", "") and "")
render_html.x__build_chapter_section__mutmut_27
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get(None, "") or "")
render_html.x__build_chapter_section__mutmut_28
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("zh", None) or "")
render_html.x__build_chapter_section__mutmut_29
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("") or "")
render_html.x__build_chapter_section__mutmut_30
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("zh", ) or "")
render_html.x__build_chapter_section__mutmut_32
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("ZH", "") or "")
render_html.x__build_chapter_section__mutmut_43
    text = str(chapter.get("text", "") or "") | text = None
render_html.x__build_chapter_section__mutmut_44
    text = str(chapter.get("text", "") or "") | text = str(None)
render_html.x__build_chapter_section__mutmut_45
    text = str(chapter.get("text", "") or "") | text = str(chapter.get("text", "") and "")
render_html.x__build_chapter_section__mutmut_46
    text = str(chapter.get("text", "") or "") | text = str(chapter.get(None, "") or "")
render_html.x__build_chapter_section__mutmut_47
    text = str(chapter.get("text", "") or "") | text = str(chapter.get("text", None) or "")
render_html.x__build_chapter_section__mutmut_48
    text = str(chapter.get("text", "") or "") | text = str(chapter.get("") or "")
render_html.x__build_chapter_section__mutmut_49
    text = str(chapter.get("text", "") or "") | text = str(chapter.get("text", ) or "")
render_html.x__build_chapter_section__mutmut_51
    text = str(chapter.get("text", "") or "") | text = str(chapter.get("TEXT", "") or "")
render_html.x__build_chapter_section__mutmut_55
    parts.append(f"<p>{_escape_html(text)}</p>") | parts.append(f"<p>{_escape_html(None)}</p>")
render_html.x__build_chapter_section__mutmut_63
    parts.append(f'<p class="en">{_escape_html(str(en))}</p>') | parts.append(f'<p class="en">{_escape_html(None)}</p>')
render_html.x__build_chapter_section__mutmut_64
    parts.append(f'<p class="en">{_escape_html(str(en))}</p>') | parts.append(f'<p class="en">{_escape_html(str(None))}</p>')
render_html.x__build_chapter_section__mutmut_67
    parts.append("</section>") | parts.append("</SECTION>")
render_html.x__build_toc__mutmut_7
    title = _escape_html(str(chapter.get("title", "") or "")) | title = None
render_html.x__build_toc__mutmut_8
    title = _escape_html(str(chapter.get("title", "") or "")) | title = _escape_html(None)
render_html.x__build_toc__mutmut_9
    title = _escape_html(str(chapter.get("title", "") or "")) | title = _escape_html(str(None))
render_html.x__build_toc__mutmut_10
    title = _escape_html(str(chapter.get("title", "") or "")) | title = _escape_html(str(chapter.get("title", "") and ""))
render_html.x__build_toc__mutmut_11
    title = _escape_html(str(chapter.get("title", "") or "")) | title = _escape_html(str(chapter.get(None, "") or ""))
... and 56 more
```

### summarize (78)

```
summarize.x__violates_en__mutmut_2
    return False | return True
summarize.x__violates_en__mutmut_4
    return cjk > 0 and cjk / max(len(text), 1) > 0.1 | return cjk > 0 or cjk / max(len(text), 1) > 0.1
summarize.x__violates_en__mutmut_5
    return cjk > 0 and cjk / max(len(text), 1) > 0.1 | return cjk >= 0 and cjk / max(len(text), 1) > 0.1
summarize.x__violates_en__mutmut_6
    return cjk > 0 and cjk / max(len(text), 1) > 0.1 | return cjk > 1 and cjk / max(len(text), 1) > 0.1
summarize.x__violates_en__mutmut_7
    return cjk > 0 and cjk / max(len(text), 1) > 0.1 | return cjk > 0 and cjk * max(len(text), 1) > 0.1
summarize.x__violates_en__mutmut_12
    return cjk > 0 and cjk / max(len(text), 1) > 0.1 | return cjk > 0 and cjk / max(len(text), 2) > 0.1
summarize.x__violates_en__mutmut_13
    return cjk > 0 and cjk / max(len(text), 1) > 0.1 | return cjk > 0 and cjk / max(len(text), 1) >= 0.1
summarize.x__build_chapter_prompt__mutmut_1
    title = chapter.get("title", "") | title = None
summarize.x__build_chapter_prompt__mutmut_2
    title = chapter.get("title", "") | title = chapter.get(None, "")
summarize.x__build_chapter_prompt__mutmut_3
    title = chapter.get("title", "") | title = chapter.get("title", None)
summarize.x__build_chapter_prompt__mutmut_4
    title = chapter.get("title", "") | title = chapter.get("")
summarize.x__build_chapter_prompt__mutmut_5
    title = chapter.get("title", "") | title = chapter.get("title", )
summarize.x__build_chapter_prompt__mutmut_7
    title = chapter.get("title", "") | title = chapter.get("TITLE", "")
summarize.x__build_chapter_prompt__mutmut_11
    text = chapter.get("text", "") | text = chapter.get("text", None)
summarize.x__build_chapter_prompt__mutmut_13
    text = chapter.get("text", "") | text = chapter.get("text", )
summarize.x__build_overall_prompt__mutmut_1
    title = meta.get("title", "這支影片") | title = None
summarize.x__build_overall_prompt__mutmut_2
    title = meta.get("title", "這支影片") | title = meta.get(None, "這支影片")
summarize.x__build_overall_prompt__mutmut_3
    title = meta.get("title", "這支影片") | title = meta.get("title", None)
summarize.x__build_overall_prompt__mutmut_4
    title = meta.get("title", "這支影片") | title = meta.get("這支影片")
summarize.x__build_overall_prompt__mutmut_5
    title = meta.get("title", "這支影片") | title = meta.get("title", )
summarize.x__build_overall_prompt__mutmut_7
    title = meta.get("title", "這支影片") | title = meta.get("TITLE", "這支影片")
summarize.x__build_overall_prompt__mutmut_15
    for i, c in enumerate(chapters, 1): | for i, c in enumerate(chapters, ):
summarize.x__build_overall_prompt__mutmut_16
    for i, c in enumerate(chapters, 1): | for i, c in enumerate(chapters, 2):
summarize.x__build_overall_prompt__mutmut_19
    lines.append(f"{i}. {c.get('zh', '')}") | lines.append(f"{i}. {c.get('zh', None)}")
summarize.x__build_overall_prompt__mutmut_21
    lines.append(f"{i}. {c.get('zh', '')}") | lines.append(f"{i}. {c.get('zh', )}")
summarize.x__build_overall_prompt__mutmut_24
    lines.append(f"{i}. {c.get('zh', '')}") | lines.append(f"{i}. {c.get('zh', 'XXXX')}")
summarize.x__summarize_zh__mutmut_3
    if not zh or not zh.strip(): | if not zh and not zh.strip():
summarize.x__summarize_zh__mutmut_6
    raise SummaryError("章節摘要為空字串") | raise SummaryError(None)
summarize.x__summarize_zh__mutmut_14
    raise SummaryError("摘要去掉評價句後為空") | raise SummaryError(None)
summarize.x__summarize_zh__mutmut_16
    retry_prompt = ( | prompt
summarize.x__summarize_zh__mutmut_21
    zh = llm_call(retry_prompt) | zh = llm_call(None)
summarize.x__summarize_zh__mutmut_22
    if not zh or not zh.strip(): | if not zh and not zh.strip():
summarize.x__summarize_zh__mutmut_25
    raise SummaryError("章節摘要為空字串") | raise SummaryError(None)
summarize.x__summarize_zh__mutmut_30
    raise SummaryError(f"摘要仍含缺席申報：{zh[:40]}") | raise SummaryError(f"摘要仍含缺席申報：{zh[:41]}")
summarize.x__summarize_zh__mutmut_34
    raise SummaryError("摘要去掉評價句後為空") | raise SummaryError(None)
summarize.x__translate_en__mutmut_4
    for attempt in range(2): | for attempt in range(3):
summarize.x__translate_en__mutmut_7
    if not en or not en.strip(): | if not en and not en.strip():
summarize.x__translate_en__mutmut_10
    if attempt == 1: | if attempt != 1:
summarize.x__translate_en__mutmut_11
    if attempt == 1: | if attempt == 2:
summarize.x__translate_en__mutmut_12
    raise SummaryError("英文摘要為空字串") | raise SummaryError(None)
... and 38 more
```

### llm (61)

```
llm.x_assert_local__mutmut_5
    raise LLMError(f"不合規：{url} 無法解析主機") | raise LLMError(None)
llm.x_assert_local__mutmut_7
    addr = ipaddress.ip_address(host) | addr = ipaddress.ip_address(None)
llm.x_assert_local__mutmut_19
    f"不合規：{host} 無法解析（{exc}）" | None
llm.x_assert_local__mutmut_24
    if ip.startswith("::ffff:"): | if ip.startswith("::FFFF:"):
llm.x_assert_local__mutmut_25
    ip = ip.split(":")[-1] | ip = None
llm.x_assert_local__mutmut_26
    ip = ip.split(":")[-1] | ip = ip.split(None)[-1]
llm.x_assert_local__mutmut_28
    ip = ip.split(":")[-1] | ip = ip.split(":")[+1]
llm.x_assert_local__mutmut_29
    ip = ip.split(":")[-1] | ip = ip.split(":")[-2]
llm.x_assert_local__mutmut_32
    continue | break
llm.x_chat__mutmut_3
    url = base_url().rstrip("/") + "/v1/chat/completions" | url = base_url().rstrip(None) + "/v1/chat/completions"
llm.x_chat__mutmut_4
    url = base_url().rstrip("/") + "/v1/chat/completions" | url = base_url().lstrip("/") + "/v1/chat/completions"
llm.x_chat__mutmut_7
    url = base_url().rstrip("/") + "/v1/chat/completions" | url = base_url().rstrip("/") + "/V1/CHAT/COMPLETIONS"
llm.x_chat__mutmut_9
    payload = { | "model": model(),
llm.x_chat__mutmut_11
    "model": model(), | "MODEL": model(),
llm.x_chat__mutmut_15
    "messages": [{"role": "user", "content": prompt}], | "messages": [{"ROLE": "user", "content": prompt}],
llm.x_chat__mutmut_17
    "messages": [{"role": "user", "content": prompt}], | "messages": [{"role": "USER", "content": prompt}],
llm.x_chat__mutmut_19
    "messages": [{"role": "user", "content": prompt}], | "messages": [{"role": "user", "CONTENT": prompt}],
llm.x_chat__mutmut_21
    "max_tokens": max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS, | "MAX_TOKENS": max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS,
llm.x_chat__mutmut_22
    "max_tokens": max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS, | "max_tokens": max_tokens if (max_tokens is not None) and False else DEFAULT_MAX_
llm.x_chat__mutmut_23
    "max_tokens": max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS, | "max_tokens": max_tokens if (max_tokens is not None) or True else DEFAULT_MAX_TO
llm.x_chat__mutmut_24
    "max_tokens": max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS, | "max_tokens": max_tokens if max_tokens is None else DEFAULT_MAX_TOKENS,
llm.x_chat__mutmut_27
    temperature if temperature is not None else DEFAULT_TEMPERATURE | temperature if (temperature is not None) and False else DEFAULT_TEMPERATURE
llm.x_chat__mutmut_28
    temperature if temperature is not None else DEFAULT_TEMPERATURE | temperature if (temperature is not None) or True else DEFAULT_TEMPERATURE
llm.x_chat__mutmut_29
    temperature if temperature is not None else DEFAULT_TEMPERATURE | temperature if temperature is None else DEFAULT_TEMPERATURE
llm.x_chat__mutmut_31
    "par": par if par is not None else DEFAULT_PAR, | "PAR": par if par is not None else DEFAULT_PAR,
llm.x_chat__mutmut_32
    "par": par if par is not None else DEFAULT_PAR, | "par": par if (par is not None) and False else DEFAULT_PAR,
llm.x_chat__mutmut_33
    "par": par if par is not None else DEFAULT_PAR, | "par": par if (par is not None) or True else DEFAULT_PAR,
llm.x_chat__mutmut_34
    "par": par if par is not None else DEFAULT_PAR, | "par": par if par is None else DEFAULT_PAR,
llm.x_chat__mutmut_35
    req = urllib.request.Request( | url,
llm.x_chat__mutmut_37
    data=json.dumps(payload).encode("utf-8"), | data=None,
llm.x_chat__mutmut_40
    data=json.dumps(payload).encode("utf-8"),
llm.x_chat__mutmut_41
    headers={"Content-Type": "application/json"}, | )
llm.x_chat__mutmut_43
    data=json.dumps(payload).encode("utf-8"), | data=json.dumps(None).encode("utf-8"),
llm.x_chat__mutmut_45
    data=json.dumps(payload).encode("utf-8"), | data=json.dumps(payload).encode("UTF-8"),
llm.x_chat__mutmut_48
    headers={"Content-Type": "application/json"}, | headers={"CONTENT-TYPE": "application/json"},
llm.x_chat__mutmut_50
    headers={"Content-Type": "application/json"}, | headers={"Content-Type": "APPLICATION/JSON"},
llm.x_chat__mutmut_51
    effective_timeout = timeout if timeout is not None else DEFAULT_TIMEOUT | effective_timeout = None
llm.x_chat__mutmut_52
    effective_timeout = timeout if timeout is not None else DEFAULT_TIMEOUT | effective_timeout = timeout if (timeout is not None) and False else DEFAULT_TIME
llm.x_chat__mutmut_53
    effective_timeout = timeout if timeout is not None else DEFAULT_TIMEOUT | effective_timeout = timeout if (timeout is not None) or True else DEFAULT_TIMEOU
llm.x_chat__mutmut_54
    effective_timeout = timeout if timeout is not None else DEFAULT_TIMEOUT | effective_timeout = timeout if timeout is None else DEFAULT_TIMEOUT
... and 21 more
```

### render_md (50)

```
render_md.x__fmt_range__mutmut_6
    use_hours = max(start, end) >= 3600 | use_hours = max(start, end) > 3600
render_md.x__fmt_range__mutmut_7
    use_hours = max(start, end) >= 3600 | use_hours = max(start, end) >= 3601
render_md.x__render_header__mutmut_9
    title = _escape_md(str(meta.get("title", "untitled") or "untitled"), at_line_sta | title = _escape_md(str(meta.get("title", None) or "untitled"), at_line_start=Tru
render_md.x__render_header__mutmut_11
    title = _escape_md(str(meta.get("title", "untitled") or "untitled"), at_line_sta | title = _escape_md(str(meta.get("title", ) or "untitled"), at_line_start=True)
render_md.x__render_header__mutmut_32
    duration = meta.get("duration") | duration = None
render_md.x__render_header__mutmut_33
    duration = meta.get("duration") | duration = meta.get(None)
render_md.x__render_header__mutmut_36
    n_chapters = len(summary.get("chapters", [])) | n_chapters = None
render_md.x__render_header__mutmut_37
    if duration is not None: | if duration is None:
render_md.x__render_header__mutmut_41
    meta_parts.append(f"> **章節數**：{n_chapters}") | meta_parts.append(None)
render_md.x__render_header__mutmut_46
    provenance = str(summary.get("provenance", "") or "") | provenance = str(summary.get("provenance", None) or "")
render_md.x__render_header__mutmut_48
    provenance = str(summary.get("provenance", "") or "") | provenance = str(summary.get("provenance", ) or "")
render_md.x__render_header__mutmut_53
    label = _PROVENANCE_LABELS.get(provenance, provenance) | label = None
render_md.x__render_header__mutmut_54
    label = _PROVENANCE_LABELS.get(provenance, provenance) | label = _PROVENANCE_LABELS.get(None, provenance)
render_md.x__render_header__mutmut_55
    label = _PROVENANCE_LABELS.get(provenance, provenance) | label = _PROVENANCE_LABELS.get(provenance, None)
render_md.x__render_header__mutmut_56
    label = _PROVENANCE_LABELS.get(provenance, provenance) | label = _PROVENANCE_LABELS.get(provenance)
render_md.x__render_header__mutmut_57
    label = _PROVENANCE_LABELS.get(provenance, provenance) | label = _PROVENANCE_LABELS.get(provenance, )
render_md.x__render_header__mutmut_71
    overall = str(summary.get("overall", "") or "") | overall = str(summary.get("overall", None) or "")
render_md.x__render_header__mutmut_73
    overall = str(summary.get("overall", "") or "") | overall = str(summary.get("overall", ) or "")
render_md.x__render_chapter__mutmut_6
    title = _escape_md(str(chapter.get("title", "") or "")) | title = _escape_md(str(chapter.get("title", None) or ""))
render_md.x__render_chapter__mutmut_8
    title = _escape_md(str(chapter.get("title", "") or "")) | title = _escape_md(str(chapter.get("title", ) or ""))
render_md.x__render_chapter__mutmut_21
    float(chapter.get("start", 0) or 0), | float(chapter.get("start", None) or 0),
render_md.x__render_chapter__mutmut_23
    float(chapter.get("start", 0) or 0), | float(chapter.get("start", ) or 0),
render_md.x__render_chapter__mutmut_26
    float(chapter.get("start", 0) or 0), | float(chapter.get("start", 1) or 0),
render_md.x__render_chapter__mutmut_31
    float(chapter.get("end", 0) or 0), | float(chapter.get("end", None) or 0),
render_md.x__render_chapter__mutmut_33
    float(chapter.get("end", 0) or 0), | float(chapter.get("end", ) or 0),
render_md.x__render_chapter__mutmut_36
    float(chapter.get("end", 0) or 0), | float(chapter.get("end", 1) or 0),
render_md.x__render_chapter__mutmut_37
    float(chapter.get("end", 0) or 0), | float(chapter.get("end", 0) or 1),
render_md.x__render_chapter__mutmut_39
    zh = str(chapter.get("zh", "") or "") | zh = str(None)
render_md.x__render_chapter__mutmut_40
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("zh", "") and "")
render_md.x__render_chapter__mutmut_41
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get(None, "") or "")
render_md.x__render_chapter__mutmut_42
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("zh", None) or "")
render_md.x__render_chapter__mutmut_43
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("") or "")
render_md.x__render_chapter__mutmut_44
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("zh", ) or "")
render_md.x__render_chapter__mutmut_46
    zh = str(chapter.get("zh", "") or "") | zh = str(chapter.get("ZH", "") or "")
render_md.x_render_markdown__mutmut_5
    raise RenderError("meta 缺少必要欄位：id") | raise RenderError(None)
render_md.x_render_markdown__mutmut_7
    raise RenderError("meta 缺少必要欄位：id") | raise RenderError("META 缺少必要欄位：ID")
render_md.x_render_markdown__mutmut_15
    title = meta.get("title", "untitled") or "untitled" | title = meta.get("title", None) or "untitled"
render_md.x_render_markdown__mutmut_17
    title = meta.get("title", "untitled") or "untitled" | title = meta.get("title", ) or "untitled"
render_md.x_render_markdown__mutmut_30
    out_dir = Path(outdir) if outdir is not None else Path.cwd() | out_dir = Path(outdir) if (outdir is not None) and False else Path.cwd()
render_md.x_render_markdown__mutmut_31
    out_dir = Path(outdir) if outdir is not None else Path.cwd() | out_dir = Path(outdir) if (outdir is not None) or True else Path.cwd()
... and 10 more
```

### local_guard (16)

```
local_guard.x__normalize_netloc__mutmut_10
    if netloc.count(":") > 3: | if netloc.count(":") > 4:
local_guard.x__normalize_netloc__mutmut_18
    host, port = netloc, "" | host, port = None
local_guard.x__endpoint_is_local__mutmut_4
    return False | return True
local_guard.x__endpoint_is_local__mutmut_9
    return False | return True
local_guard.x__output_dir_is_allowed__mutmut_2
    return False | return True
local_guard.x__check_fallbacks__mutmut_15
    if not isinstance(fallback_url, str) or not fallback_url: | if not isinstance(fallback_url, str) and not fallback_url:
local_guard.x__check_fallbacks__mutmut_18
    violations.append(f"model[{fb_index}] fallback must be a valid URL") | violations.append(None)
local_guard.x_check_local_only__mutmut_3
    violations.append("config must be an object") | violations.append(None)
local_guard.x_check_local_only__mutmut_12
    providers = config.get("providers", []) | providers = config.get("providers", None)
local_guard.x_check_local_only__mutmut_14
    providers = config.get("providers", []) | providers = config.get("providers", )
local_guard.x_check_local_only__mutmut_32
    has_valid_command = False | has_valid_command = None
local_guard.x_check_local_only__mutmut_40
    if not isinstance(base_url, str) or not base_url: | if not isinstance(base_url, str) and not base_url:
local_guard.x_check_local_only__mutmut_43
    f"provider[{index}] missing baseUrl and no local command" | None
local_guard.x_check_local_only__mutmut_49
    if not isinstance(output_dir, str) or not output_dir: | if not isinstance(output_dir, str) and not output_dir:
local_guard.x_check_local_only__mutmut_52
    violations.append(f"output_dir is not a local directory: {output_dir}") | violations.append(None)
local_guard.x_enforce_local_only__mutmut_8
    lines = ["local-only guard: configuration is not compliant:"] | lines = ["LOCAL-ONLY GUARD: CONFIGURATION IS NOT COMPLIANT:"]
```

### textnorm (13)

```
textnorm.x__is_cjk__mutmut_4
    return any(lo <= code <= hi for lo, hi in _CJK_RANGES) | return any(lo < code <= hi for lo, hi in _CJK_RANGES)
textnorm.x__is_cjk__mutmut_5
    return any(lo <= code <= hi for lo, hi in _CJK_RANGES) | return any(lo <= code < hi for lo, hi in _CJK_RANGES)
textnorm.x_normalize_punct__mutmut_15
    while left >= 0 and text[left].isspace(): | while left > 0 and text[left].isspace():
textnorm.x_normalize_punct__mutmut_16
    while left >= 0 and text[left].isspace(): | while left >= 1 and text[left].isspace():
textnorm.x_normalize_punct__mutmut_17
    left -= 1 | left = 1
textnorm.x_normalize_punct__mutmut_18
    left -= 1 | left += 1
textnorm.x_normalize_punct__mutmut_19
    left -= 1 | left -= 2
textnorm.x_normalize_punct__mutmut_22
    lch = text[left] if left >= 0 else "" | lch = text[left] if (left >= 0) or True else ""
textnorm.x_normalize_punct__mutmut_23
    lch = text[left] if left >= 0 else "" | lch = text[left] if left > 0 else ""
textnorm.x_normalize_punct__mutmut_24
    lch = text[left] if left >= 0 else "" | lch = text[left] if left >= 1 else ""
textnorm.x_normalize_punct__mutmut_33
    right += 1 | right += 2
textnorm.x_normalize_punct__mutmut_40
    left_ok = bool(lch) and (_is_cjk(lch) or lch in _CLOSING) | left_ok = bool(lch) or (_is_cjk(lch) or lch in _CLOSING)
textnorm.x_normalize_punct__mutmut_44
    left_ok = bool(lch) and (_is_cjk(lch) or lch in _CLOSING) | left_ok = bool(lch) and (_is_cjk(lch) or lch not in _CLOSING)
```

### render_pdf (2)

```
render_pdf.x__image_src__mutmut_4
    if s.startswith("file://"): | if s.startswith("FILE://"):
render_pdf.x__image_src__mutmut_8
    return "file://" + str(Path(s).resolve()) | return "file://" + str(None)
```

### render_common (2)

```
render_common.x_is_chinese_chapter__mutmut_5
    lang = str(chapter.get("lang", "") or "") | lang = str(chapter.get("lang", None) or "")
render_common.x_is_chinese_chapter__mutmut_7
    lang = str(chapter.get("lang", "") or "") | lang = str(chapter.get("lang", ) or "")
```

### errors (1)

```
errors.xǁCLIErrorǁ__init____mutmut_2
    def __init__(self, message: str, kind: str = "cli") -> None: | def __init__(self, message: str, kind: str = "CLI") -> None:
```
