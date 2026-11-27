# Known test gaps

A whole-project mutation scan ran on 2026-11-27: 5178 mutants, 2985 killed.
Triaging the 1720 survivors removed 409 that no test should assert on
(message wording, type placeholders, exit codes, header casing).

**1311 real gaps remain.** A gap means: change this line and the suite
stays green. It does not mean the code is wrong today -- it means no test
would tell you if it broke tomorrow.

## When to worry

Do not read the count as a to-do list. Read the module you are about to
change, and if it is High, add a test before you touch it. That is the
whole rule; the numbers below only tell you where to look.

## High — fix a gap before changing this module

- `cli` (336 gaps) — 使用者直接呼叫，錯誤訊息與出口碼會外露
- `fetch` (175 gaps) — 未鎖住的分支可能造成任意下載或路徑逃逸
- `local_guard` (16 gaps) — 未鎖住的分支可能造成任意下載或路徑逃逸

## Medium — expect a gap, add a test with the change

- `chapters` (130 gaps) — 輸出錯誤可見但不會造成損害
- `transcribe` (125 gaps) — 逐字稿錯了，摘要也跟著錯
- `vtt` (102 gaps) — 逐字稿錯了，摘要也跟著錯
- `render_html` (96 gaps) — 版面或轉義錯誤會直接出現在成品
- `summarize` (78 gaps) — 輸出錯誤可見但不會造成損害
- `llm` (61 gaps) — 錯誤分類影響診斷，不影響輸出內容
- `render_md` (50 gaps) — 版面或轉義錯誤會直接出現在成品
- `textnorm` (13 gaps) — 逐字稿錯了，摘要也跟著錯
- `render_pdf` (2 gaps) — 版面或轉義錯誤會直接出現在成品
- `render_common` (2 gaps) — 版面或轉義錯誤會直接出現在成品

## Low — safe to ignore until you are already in the file

- `frames` (124 gaps) — 頂多少幾張圖，不影響文字正確性
- `errors` (1 gaps) — 內部工具函式

## What a gap is not

- Not a bug. The code does what it does; nothing here is known-broken.
- Not debt you must clear. Most will never be touched again.
- Not a coverage number. Line coverage can be 100% and still miss every
  branch boundary; this list is about behaviour, not lines executed.

## How to close one

Pick a mutant below, apply the before/after diff by hand, and watch the
suite. If it stays green, that behaviour is untested -- write the test that
fails on the mutant, then restore. The mutant id is stable, so a closed gap
can be recorded by id rather than by re-running the whole scan.

## The gaps

### cli — 336 gaps, 高 risk

使用者直接呼叫，錯誤訊息與出口碼會外露.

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
... 311 more
```

### fetch — 175 gaps, 高 risk

未鎖住的分支可能造成任意下載或路徑逃逸.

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
... 150 more
```

### chapters — 130 gaps, 中 risk

輸出錯誤可見但不會造成損害.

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
... 105 more
```

### transcribe — 125 gaps, 中 risk

逐字稿錯了，摘要也跟著錯.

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
... 100 more
```

### frames — 124 gaps, 低 risk

頂多少幾張圖，不影響文字正確性.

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
... 99 more
```

### vtt — 102 gaps, 中 risk

逐字稿錯了，摘要也跟著錯.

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
... 77 more
```

### render_html — 96 gaps, 中 risk

版面或轉義錯誤會直接出現在成品.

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
... 71 more
```

### summarize — 78 gaps, 中 risk

輸出錯誤可見但不會造成損害.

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
... 53 more
```

### llm — 61 gaps, 中 risk

錯誤分類影響診斷，不影響輸出內容.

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
... 36 more
```

### render_md — 50 gaps, 中 risk

版面或轉義錯誤會直接出現在成品.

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
... 25 more
```

### local_guard — 16 gaps, 高 risk

未鎖住的分支可能造成任意下載或路徑逃逸.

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

### textnorm — 13 gaps, 中 risk

逐字稿錯了，摘要也跟著錯.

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

### render_pdf — 2 gaps, 中 risk

版面或轉義錯誤會直接出現在成品.

```
render_pdf.x__image_src__mutmut_4
    if s.startswith("file://"): | if s.startswith("FILE://"):
render_pdf.x__image_src__mutmut_8
    return "file://" + str(Path(s).resolve()) | return "file://" + str(None)
```

### render_common — 2 gaps, 中 risk

版面或轉義錯誤會直接出現在成品.

```
render_common.x_is_chinese_chapter__mutmut_5
    lang = str(chapter.get("lang", "") or "") | lang = str(chapter.get("lang", None) or "")
render_common.x_is_chinese_chapter__mutmut_7
    lang = str(chapter.get("lang", "") or "") | lang = str(chapter.get("lang", ) or "")
```

### errors — 1 gaps, 低 risk

內部工具函式.

```
errors.xǁCLIErrorǁ__init____mutmut_2
    def __init__(self, message: str, kind: str = "cli") -> None: | def __init__(self, message: str, kind: str = "CLI") -> None:
```
