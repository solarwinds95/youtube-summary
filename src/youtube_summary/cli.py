"""youtube_summary.cli — 命令列介面。"""

from __future__ import annotations

import argparse
import os
import json
import re
import sys
import shutil
import traceback
import time
from datetime import datetime, timezone
from pathlib import Path

from .local_guard import enforce_local_only


from .errors import CLIError

_VALID_FORMATS = ("md", "pdf", "html")

_REQUIRED_MB = 5000
_STALE_TMP_HOURS = 24


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="youtube-summary")
    parser.add_argument("url", help="YouTube 影片網址")
    parser.add_argument("-o", "--output", dest="output",
                        help="輸出目錄（預設 $YT_OUTPUT_DIR 或 ~/ai_workspace/youtube_summary）")
    parser.add_argument("-f", "--force", dest="force", action="store_true",
                        help="覆蓋已存在的輸出")
    parser.add_argument("-y", "--yes", dest="yes", action="store_true",
                        help="對長影片警告跳過確認")
    parser.add_argument("--no-frames", dest="no_frames", action="store_true",
                        help="跳過畫面抽樣（只產文字摘要）")
    parser.add_argument("--whisper", dest="whisper", action="store_true",
                        help="強制用本地轉錄（忽略現有字幕）")
    parser.add_argument("--lang", dest="lang", default="zh-TW",
                        help="偏好的字幕語言（預設 zh-TW）")
    parser.add_argument("-v", "--verbose", dest="verbose", action="store_true",
                        help="詳細輸出")
    parser.add_argument("--format", dest="format", default="md",
                        help="輸出格式，逗號分隔（預設 md）")
    parser.add_argument("--stage", dest="stage", choices=["text", "frames"],
                    default=None,
                    help="執行階段：text=只產文字摘要（預設）、frames=補完畫面與 PDF")
    parser.add_argument("--keep-temp", action="store_true",
                        help="保留中間檔（除錯用）")
    return parser


def parse_formats(raw: str) -> list[str]:
    """把逗號分隔的格式字串轉為小寫、去重後的清單，md 永遠包含。"""
    if not raw or not str(raw).strip():
        raise CLIError("--format 不可為空；合法值：md, pdf, html")
    parts = [p.strip().lower() for p in str(raw).split(",") if p.strip()]
    unknown = [p for p in parts if p not in _VALID_FORMATS]
    if unknown:
        raise CLIError(
            f"未知的格式：{', '.join(unknown)}；合法值：md, pdf, html"
        )
    seen = set()
    result: list[str] = []
    for p in parts:
        if p not in seen:
            seen.add(p)
            result.append(p)
    if "md" not in seen:
        result.insert(0, "md")
    return result



def should_check_vision(opts, missing: list[str]) -> bool:
    """要不要做視覺流程（驗環境 + 抽幀 + 描述）。

    唯一判準，由 main() 算一次往下傳。missing 是必傳參數，沒有 fallback。

    ⚠️ 接線在工單 05：本函式目前（工單 02 完成時）**還沒有 production
    呼叫者**，只有測試會呼叫。main() 接上它之後才有實際作用。

    為什麼不給預設值：上一版讓 missing=None 時退回看請求格式，
    於是 main（看 missing）與 run_pipeline（看請求格式）會給出不同答案。
    實例：--format md,pdf 且 pdf 已存在、md 缺時，
    main 判 False 不驗環境，run_pipeline 判 True 卻去抽幀並覆寫既有 pdf。

    拒絕 fallback 是刻意的：兩個地方算同一件事，就一定會分岔。
    """
    if opts.get("no_frames"):
        return False
    return "pdf" in missing or "html" in missing


def _check_disk_space(path: Path, required_mb: int = _REQUIRED_MB) -> None:
    """磁碟空間不足時抛 CLIError。

    path 可能還不存在（呼叫端隨後才 mkdir），所以往上找第一個
    既存的祖先。直接對不存在的路徑呼叫 shutil.disk_usage 會抛
    ENOENT，讓「目錄沒建」偽裝成「讀不到磁碟」。
    """
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        free_mb = shutil.disk_usage(probe).free // (1024 * 1024)
    except OSError as exc:
        raise CLIError(f"無法讀取磁碟空間：{exc}") from exc
    if free_mb < required_mb:
        raise CLIError(
            f"磁碟空間不足：剩 {free_mb}MB，需要 {required_mb}MB"
        )


def _sweep_stale_tmp(output_dir: Path, max_age_hours: float = _STALE_TMP_HOURS) -> int:
    """刪掉 outdir/.tmp/ 下超過 max_age_hours 的子目錄，回傳刪除數量。"""
    tmp_root = output_dir / ".tmp"
    if not tmp_root.is_dir():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for entry in tmp_root.iterdir():
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def check_reuse(outdir, video_id: str, force: bool):
    """已存在且非 --force → 回既有路徑；否則 None。目錄不存在也回 None。"""
    outdir = Path(outdir)
    if not outdir.is_dir():
        return None
    pattern = f"{video_id}-*.md"
    matches = sorted(outdir.glob(pattern))
    if not force and matches:
        return matches[0]
    return None

from .fetch import fetch_audio, fetch_meta, fetch_subs, fetch_video
from .vtt import parse_vtt, pick_source
from .transcribe import transcribe
from .chapters import split_chapters
from .summarize import summarize_all
from .frames import _has_visual_cue, allocate_frames, extract_frames, pick_timestamps
from .render_md import render_markdown
from .render_pdf import render_pdf
from .render_html import render_html

def check_duration(duration_sec: int, yes_flag: bool) -> None:
    """超過 2 小時且未設 --yes 就拋 CLIError。"""
    if duration_sec > 7200 and not yes_flag:
        raise CLIError(
            f"影片長度 {duration_sec} 秒超過 2 小時（7200 秒），請加入 --yes 繼續"
        )


def record_failure(outdir, url: str, video_id: str, error: str, kind: str) -> None:
    """append 一行 JSON 到 <outdir>/failures.jsonl。"""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    entry = {
        "url": url,
        "video_id": video_id,
        "error": error,
        "kind": kind,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    with (outdir / "failures.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def acquire_transcript(source, url: str, lang: str, workdir, whisper: bool):
    """依 source["kind"] 取得逐字稿，回 (transcript, provenance)。

    description 分支的切段規則：
      1. 按句末標點切句：。！？！!?.
      2. 每句一段，給遞增的假時間軸，每段固定 5 秒：
         第 1 句 0–5、第 2 句 5–10，……
      3. 最後一段的 end = 段數 × 5
      4. 空說明欄 → 拋 CLIError（不可回空 transcript）
      5. 說明欄沒有真實時間軸，假時間軸是為了讓下游運作
    """
    if whisper:
        audio = fetch_audio(url, Path(workdir))
        transcript = transcribe(audio, Path(workdir))
        return transcript, "whisper"

    kind = source.get("kind")
    if kind in ("manual", "auto"):
        vtt_path = fetch_subs(url, lang, auto=(kind == "auto"), outdir=Path(workdir))
        text = vtt_path.read_text(encoding="utf-8") if vtt_path else ""
        transcript = parse_vtt(text)
        return transcript, kind

    if kind == "description":
        description = source.get("description") or ""
        if not description.strip():
            raise CLIError("說明欄為空，無法產生逐字稿")
        sentences = re.split(r"[。！？!?.]", description)
        sentences = [s.strip() for s in sentences if s.strip()]
        transcript = []
        for i, sentence in enumerate(sentences):
            start = i * 5
            end = (i + 1) * 5
            transcript.append({"start": start, "end": end, "text": sentence})
        return transcript, "description"

    if kind == "whisper":
        audio = fetch_audio(url, Path(workdir))
        transcript = transcribe(audio, Path(workdir))
        return transcript, "whisper"

    raise CLIError(f"不支援的字幕來源：{kind}")


def _split_by_chapter(flat: list[Path | None],
                      counts: list[int]) -> list[list[Path]]:
    """把扁平結果按每章張數切開，過濾 None。

    ⚠️ 這是本工單的**臨時橋接**。工單 04 會用 _extract_and_describe
    取代整個抽幀段（逐章呼叫 extract_frames，直接產出巢狀）。
    04 合併後刪掉這個函式**與它的兩個單元測試**。
    """
    out: list[list[Path]] = []
    pos = 0
    for n in counts:
        out.append([p for p in flat[pos:pos + n] if p is not None])
        pos += n
    return out


def run_pipeline(url: str, opts, tmp_dir, out_dir) -> dict:
    """從 fetch_meta 到產出的完整流程。

    回 {"md": Path, "pdf": Path|None, "html": Path|None}。
    md 永遠產；--no-frames 不呼叫 extract_frames（但 HTML 仍產）；
    章節為空 → CLIError。
    """
    tmp_dir = Path(tmp_dir)
    out_dir = Path(out_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    def opt(key, default=None):
        if isinstance(opts, dict):
            return opts.get(key, default)
        return getattr(opts, key, default)

    meta = fetch_meta(url)
    duration_sec = int(meta.get("duration", 0) or 0)

    check_duration(duration_sec, opt("yes", False))

    source = pick_source(meta, prefer=opt("lang", "zh-TW"))
    chosen_lang = source.get("lang") or opt("lang", "zh-TW")
    transcript, _provenance = acquire_transcript(
        source, url, chosen_lang, tmp_dir, opt("whisper", False)
    )

    chapters = split_chapters(meta, transcript)
    if not chapters:
        raise CLIError("章節為空，無法產出摘要")

    summarized_chapters, overall = summarize_all(chapters, meta, chosen_lang)
    summary = {
        "chapters": summarized_chapters,
        "overall": overall,
        "provenance": _provenance,
    }

    raw_formats = opt("format", ["md"])
    if isinstance(raw_formats, str):
        formats = parse_formats(raw_formats)
    else:
        formats = list(raw_formats)

    no_frames = opt("no_frames", False)
    results: dict = {"md": None, "pdf": None, "html": None}

    # md 永遠產
    results["md"] = render_markdown(summary, meta, outdir=out_dir)

    # 抓影片並擷取幀（除非 no-frames）
    # 純 md 輸出不下載影片（節省時間與頻寬）。若要 md 內嵌圖片，
    # 需同時指定 pdf 或 html。
    video_path = None
    frames = None
    counts: list[int] = []
    needs_frames = (not no_frames) and ("pdf" in formats or "html" in formats)
    if needs_frames:
        video_path = fetch_video(url, tmp_dir)
        chapters_list = chapters
        cue_flags = [_has_visual_cue(c.get("text", "")) for c in chapters]
        counts = allocate_frames(chapters, float(meta.get("duration") or 0), cue_flags=cue_flags)
        timestamps_all: list[float] = []
        for chapter, n_frames in zip(chapters_list, counts):
            chapter_text = chapter.get("text", "")
            if n_frames > 0:
                timestamps_all.extend(pick_timestamps(chapter, chapter_text, count=n_frames))
        frames_dir = out_dir / "frames" / str(meta["id"])
        frames = extract_frames(video_path, timestamps_all, frames_dir)

    # cfs 要算在 if 外面，否則 --format md,html 會 UnboundLocalError
    cfs = _split_by_chapter(frames or [], counts) if needs_frames else []
    if "pdf" in formats:
        results["pdf"] = render_pdf(summary, meta, frames=cfs, outdir=out_dir)
    if "html" in formats:
        results["html"] = render_html(summary, meta, frames=cfs, outdir=out_dir)

    return results


def _run_frames_stage(url: str, output_dir, video_id: str, opts) -> int:
    """frames 階段：找既有 MD，補完畫面與 PDF/HTML。
    
    找不到 MD → 回 1（不重跑完整流程）。
    """
    output_dir = Path(output_dir)
    
    # 找 <output_dir>/<video_id>-*.md
    pattern = f"{video_id}-*.md"
    matches = sorted(output_dir.glob(pattern))
    
    if not matches:
        print(f"錯誤：找不到 {video_id}-*.md（{output_dir}）", file=sys.stderr)
        print("frames 階段需要既有文字摘要，請先執行完整流程。", file=sys.stderr)
        return 1
    
    md_path = matches[0]
    
    # 讀取 MD，重新 split_chapters
    md_content = md_path.read_text(encoding="utf-8")
    
    # 從 MD 提取章節資訊（簡單解析 ## 章節 區塊）
    # 由於 MD 裡沒有 structured 資料，我們需要重新跑前段流程來取得 chapters
    # 但為了簡化，這裡只做後段：抽幀 + describe_frame + 重寫 MD
    
    # 先重新跑前段取得必要資料
    meta = fetch_meta(url)
    
    source = pick_source(meta, prefer=opts.get("lang", "zh-TW"))
    chosen_lang = source.get("lang") or opts.get("lang", "zh-TW")
    transcript, _provenance = acquire_transcript(
        source, url, chosen_lang, output_dir, opts.get("whisper", False)
    )
    
    chapters = split_chapters(meta, transcript)
    if not chapters:
        print("錯誤：章節為空", file=sys.stderr)
        return 1
    
    summarized_chapters, overall = summarize_all(chapters, meta, chosen_lang)
    summary = {
        "chapters": summarized_chapters,
        "overall": overall,
        "provenance": _provenance,
    }
    
    # 抽幀
    video_path = fetch_video(url, output_dir)
    chapters_list = chapters
    cue_flags = [_has_visual_cue(c.get("text", "")) for c in chapters]
    counts = allocate_frames(chapters, float(meta.get("duration") or 0), cue_flags=cue_flags)
    timestamps_all: list[float] = []
    for chapter, n_frames in zip(chapters_list, counts):
        chapter_text = chapter.get("text", "")
        if n_frames > 0:
            timestamps_all.extend(pick_timestamps(chapter, chapter_text, count=n_frames))
    frames = extract_frames(video_path, timestamps_all, output_dir / "frames" / video_id)
    # 抽幀結果是扁平的（每章可能有 0..n 張，含 None 表示該張失敗）。
    # 分章由 _split_by_chapter 負責：它按 counts 切開，並過濾掉 None。
    # 過濾要在分章「之後」做，扁平階段先濾會讓後面章節整批前移、對錯章。
    #
    # 分好的巢狀清單才交給 renderer（契約 list[list[Path]]）。
    # D1 ticket 01 之前 renderer 拿的是扁平清單並用 frames[i-1] 取圖，
    # 那是章節錯位的來源；本工單已改成巢狀，錯位問題不再存在。
    
    # 重寫 MD。用 out_path 指定既有檔案，否則標題若變了會多出一份，
    # 舊的留著，同一個影片兩份 md。
    results: dict = {"md": None, "pdf": None, "html": None}
    results["md"] = render_markdown(summary, meta, outdir=output_dir, out_path=md_path)
    
    # 依 --format 產 PDF/HTML
    raw_formats = opts.get("format", ["md"])
    if isinstance(raw_formats, str):
        formats = parse_formats(raw_formats)
    else:
        formats = list(raw_formats)
    
    # 把扁平的抽幀結果按章節切開，renderer 收 list[list[Path]]。
    # 這個階段一定要算，因為下面的 pdf/html 迴圈都用到它。
    _cfs = _split_by_chapter(frames or [], counts)

    if "pdf" in formats:
        results["pdf"] = render_pdf(summary, meta, frames=_cfs, outdir=output_dir)
    if "html" in formats:
        results["html"] = render_html(summary, meta, frames=_cfs, outdir=output_dir)
    
    print(f"輸出：{results['md']}")
    if results.get("pdf"):
        print(f"PDF：{results['pdf']}")
    if results.get("html"):
        print(f"HTML：{results['html']}")
    
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Default output: --output, then $YT_OUTPUT_DIR, then the first entry of the
    # guard's own allowlist. Deriving it from the allowlist (rather than from
    # Path.home()) is what keeps a bare `youtube-summary <url>` from being
    # rejected by enforce_local_only on the very next line -- the guard permits
    # writes only inside those roots, so the default has to be one of them.
    from .local_guard import ALLOWED_OUTPUT_DIRS

    output_dir = (
        args.output
        or os.environ.get("YT_OUTPUT_DIR")
        or str(Path(ALLOWED_OUTPUT_DIRS[0]) / "youtube_summary")
    )

    # enforce_local_only 不可包在 try/except Exception 裡，
    # 讓 SystemExit 穿透出去
    config = {
        "providers": [{"baseUrl": "http://127.0.0.1:1234/v1"}],
        "model": {"fallbacks": []},
    }
    enforce_local_only(config, output_dir)

    # 層 3：啟動時掃掉殘留 .tmp
    _sweep_stale_tmp(Path(output_dir))

    # 從 URL 提取 video_id
    m = re.search(r"(?:v=|/)([0-9A-Za-z_-]{11})", args.url)
    if m is None:
        # 不要退化成 "unknown"：check_reuse 會 glob "unknown-*.md"，把先前
        # 跑過的非 YouTube 殘檔誤認為「這支已存在」而直接跳過。
        msg = f"無法從 URL 取出 video id：{args.url}"
        record_failure(output_dir, args.url, "unknown", msg, "invalid_url")
        print(msg, file=sys.stderr)
        return 1
    video_id = m.group(1)

    # 重複檢查
    existing = check_reuse(output_dir, video_id, args.force)
    if existing:
        print(f"已存在：{existing}")
        return 0

    opts = {
        "format": parse_formats(args.format),
        "no_frames": args.no_frames,
        "force": args.force,
        "yes": args.yes,
        "whisper": args.whisper,
        "lang": args.lang,
    }

    # 層 4：磁碟空間檢查（用 output_dir 的 parent，因為 output_dir 可能不存在）
    _check_disk_space(Path(output_dir), required_mb=_REQUIRED_MB)

    # 層 1：中間檔寫進 .tmp/<video_id>
    tmp_root = Path(output_dir) / ".tmp" / video_id
    keep_temp = args.keep_temp

    try:
        if args.stage == "frames":
            return _run_frames_stage(args.url, output_dir, video_id, opts)

        # 預設：text 階段（全流程）
        result = run_pipeline(args.url, opts, tmp_root, output_dir)
    except CLIError as e:
        record_failure(output_dir, args.url, video_id, str(e), e.kind)
        return 1
    except Exception as e:
        # 寬恕地接住是為了讓 CLI 有友善的結束碼，但 bug 不能被靜默：
        # 沒有 traceback 的話，程式錯誤（KeyError/TypeError）跟環境錯誤
        # （網路逾時）在 failures.jsonl 裡長得一模一樣。
        record_failure(output_dir, args.url, video_id, str(e), "unknown")
        traceback.print_exc()
        return 1
    finally:
        # 層 2：清理 tmp dir（除非 --keep-temp）。frames 分支也走這裡。
        if not keep_temp:
            shutil.rmtree(tmp_root, ignore_errors=True)

    # 層 5：保留時印出大小
    if keep_temp and tmp_root.exists():
        size_mb = sum(f.stat().st_size for f in tmp_root.rglob("*") if f.is_file()) // (1024*1024)
        print(f"保留中間檔於 {tmp_root}（{size_mb}MB）", file=sys.stderr)

    print(f"輸出：{result['md']}")
    if result.get("pdf"):
        print(f"PDF：{result['pdf']}")
    if result.get("html"):
        print(f"HTML：{result['html']}")
    return 0

