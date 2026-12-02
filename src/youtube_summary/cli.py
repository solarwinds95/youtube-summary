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

from . import llm
from .local_guard import (
    _safe_write_path,
    enforce_local_only,
    reject_symlinks_in_tree,
    safe_rmtree_within,
)


from .errors import CLIError, FetchError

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
    # 預設「不抽幀」。2026-12-02 實測：抽幀會呼叫視覺模型，與摘要呼叫的
    # 文字模型搶同一台機器，14.8 分鐘影片因此跑到 26 分鐘後逾時。
    # 截圖不是預設需求，要圖時明確加 --frames。
    parser.add_argument("--frames", dest="no_frames", action="store_false",
                        default=True,
                        help="抽幀並描述畫面（預設不抽，只產文字摘要）")
    parser.add_argument("--no-frames", dest="no_frames", action="store_false",
                        help=argparse.SUPPRESS)
    parser.add_argument("--no-describe", dest="no_describe", action="store_true",
                        help="不呼叫視覺模型描述畫面（仍驗環境）")
    parser.add_argument("--whisper", dest="whisper", action="store_true",
                        help="強制用本地轉錄（忽略現有字幕）")
    parser.add_argument("--lang", dest="lang", default="zh-TW",
                        help="偏好的字幕語言（預設 zh-TW）")
    parser.add_argument("-v", "--verbose", dest="verbose", action="store_true",
                        help="詳細輸出")
    parser.add_argument("--format", dest="format", default="md",
                        help="輸出格式，逗號分隔（預設 md）")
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

    main() 算一次，結果連同 missing 傳給 run_pipeline；run_pipeline 不另行判斷。
    missing 是必傳參數，沒有預設值：兩處各算一次就會分岔。
    例：md 缺、pdf 已存在時，若 run_pipeline 只看請求格式，
    就會誤判要抽幀並覆寫既有 pdf。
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
    """刪掉 outdir/.tmp/ 下超過 max_age_hours 的子目錄，回傳刪除數量。

    .tmp 本身是 symlink 時整段跳過（工單安全-1 規則 2）。is_dir() 會跟隨 symlink，
    之後的 iterdir() 會走進外部目錄，rmtree 就會刪掉外部目錄裡超過 max_age_hours 的子目錄。
    """
    tmp_root = output_dir / ".tmp"
    if tmp_root.is_symlink():
        return 0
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


# 各格式的檔名必須與 renderer 一致：md/pdf 帶 slug，html 不帶。
# render_html 寫的是 <video_id>.html（自始如此）；若用 "-*" 會永遠找不到。
_OUTPUT_PATTERNS = {
    "md": "{vid}-*.md",
    "pdf": "{vid}-*.pdf",
    "html": "{vid}.html",
}


def make_output_dir(base_dir, meta: dict) -> str:
    """回傳這次跑的成果資料夾：<base>/<yyyymmdd>_<hhmmss>_<slug>。

    時間戳取「跑的當下」，不是影片發布日。到秒為止，因為同一支影片可能在
    一分鐘內跑第二次（改參數重跑），分鐘會撞名而互相覆蓋。

    目錄到這裡只組路徑、不建立；真正建夾由 renderer 的 _safe_mkdir 負責，
    它會拒絕 symlink 與逃出 root 的路徑（工單安全-1／安全-4）。
    """
    now = datetime.now()
    title = meta.get("title", "untitled") or "untitled"
    slug = slugify(title) or "untitled"
    stamp = f"{now.year:04d}{now.month:02d}{now.day:02d}_{now.hour:02d}{now.minute:02d}{now.second:02d}"
    return str(Path(base_dir) / f"{stamp}_{slug}")


def check_existing(outdir, video_id: str, formats: list[str],
                   ) -> tuple[dict[str, Path], list[str]]:
    """檢查 outdir 底下是否已有這支影片的產出。回 (found, missing)。

    成果資料夾帶秒級時間戳（<base>/<yyyymmdd>_<hhmmss>_<slug>/），每次跑都是
    新的夾，所以這裡不再有「跳過已完成的影片」的意思 —— 每次呼叫都該重新產出。
    保留函式與回傳形狀是因為 main() 的補產分支需要 found["md"] 來反推資料夾；
    那個分支現在只在同一次呼叫內使用，不會跨次誤認。

    found：{格式: 既有路徑}；同格式多個時取排序最後一個（最新的一份）。
    missing：尚未產出的格式，保持 formats 的順序。目錄不存在 → 全部缺。
    """
    outdir = Path(outdir)
    found: dict[str, Path] = {}
    missing: list[str] = []
    for fmt in formats:
        pattern = _OUTPUT_PATTERNS[fmt].format(vid=video_id)
        # 資料夾是 <base>/<時間戳>_<slug>/，所以要遞迴找。
        matches = sorted(outdir.rglob(pattern)) if outdir.is_dir() else []
        if matches:
            found[fmt] = matches[-1]
        else:
            missing.append(fmt)
    return found, missing


from .fetch import fetch_audio, fetch_meta, fetch_subs, fetch_video
from .vtt import parse_vtt, pick_source
from .transcribe import extract_vocabulary, transcribe
from .chapters import split_chapters
from .summarize import summarize_all
from .frames import (
    _has_visual_cue, allocate_frames, describe_chapter_frames,
    extract_frames, pick_timestamps, plan_frames_from_points, verify_vision_env,
)
from .render_common import slugify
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
    """append 一行 JSON 到 <outdir>/failures.jsonl。

    這是「記錄」，不是「閘門」（R3）：它在 main() 的 except 區塊裡被呼叫，
    若在這裡拋出，就沒有任何地方接得住，使用者拿不到結束碼。所以整段包進 try，
    任何 Exception（磁碟滿、權限錯、路徑壞、symlink 拒絕）都只印到 stderr，不往外拋。
    BaseException（KeyboardInterrupt、SystemExit）不接，照常穿出。

    failures.jsonl 是一直 append 的檔案，也是工單安全-1 點名的 symlink 穿越目標。
    先預檢（_safe_write_path），再以 O_NOFOLLOW 開檔：預檢與開檔之間若被換成
    symlink，open 會直接失敗，不會跟進到外部檔案。
    """
    try:
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        entry = {
            "url": url,
            "video_id": video_id,
            "error": error,
            "kind": kind,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        path = _safe_write_path(outdir / "failures.jsonl", root=outdir)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o644)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"無法寫入失敗記錄 {outdir}/failures.jsonl：{exc}", file=sys.stderr)


def acquire_transcript(source, url: str, lang: str, workdir, whisper: bool,
                       vocabulary: list[str] | None = None):
    """依 source["kind"] 取得逐字稿，回 (transcript, provenance)。

    vocabulary 只在走 whisper 時有用：那是從影片標題抽出來的英文專有名詞，
    餵給 whisper 的 initial_prompt 用。字幕來源不需要（YouTube 的字幕
    已經是人工或自動上架的成品，不經過我們的 ASR）。
    """
    if whisper:
        audio = fetch_audio(url, Path(workdir))
        transcript = transcribe(audio, Path(workdir), vocabulary=vocabulary)
        return transcript, "whisper"

    kind = source.get("kind")
    if kind in ("manual", "auto"):
        vtt_path = fetch_subs(url, lang, auto=(kind == "auto"), outdir=Path(workdir))
        text = vtt_path.read_text(encoding="utf-8") if vtt_path else ""
        transcript = parse_vtt(text)
        return transcript, kind

    if kind == "whisper":
        audio = fetch_audio(url, Path(workdir))
        transcript = transcribe(audio, Path(workdir), vocabulary=vocabulary)
        return transcript, "whisper"

    raise CLIError(f"不支援的字幕來源：{kind}")


def _opt(opts, key: str, default=None):
    """opts 可能是 dict（main 與測試）或帶屬性的物件；兩種都讀。"""
    if isinstance(opts, dict):
        return opts.get(key, default)
    return getattr(opts, key, default)


def _extract_and_describe(url: str, opts, chapters: list[dict], meta: dict,
                          out_dir: Path, video_path: Path | None = None,
                          tmp_dir: Path | None = None,
                          ) -> tuple[list[list[Path]], list[list[str]] | None]:
    """抽幀並描述。回 (chapter_frames, chapter_descriptions)。

    chapter_frames：每章一個子清單，已濾掉抽失敗的 None。
    chapter_descriptions：每章一個描述清單；opts["no_describe"] 時為 None。
    opts["no_frames"] 時回 ([], None)。

    run_pipeline 與 finish_pipeline 共用本函式，避免兩條路徑對
    「每章幾張、怎麼分組、怎麼過濾 None」有不同實作。

    video_path 已下載過就傳進來；否則下載到 tmp_dir（由 main() 清理）。
    tmp_dir 也沒傳時退回 out_dir/.tmp/<影片 id>。
    """
    # no_frames 要在這裡守住：呼叫端可能已決定不抽幀，但傳進來的 opts 仍帶著
    # no_frames。少了這行，--no-frames 只會跳過 verify，卻照樣下載影片與抽幀。
    if _opt(opts, "no_frames"):
        return [], None

    frames_dir = Path(out_dir) / "frames" / str(meta["id"])
    if video_path is None:
        if tmp_dir is not None:
            dl_dir = Path(tmp_dir)
        else:
            dl_dir = Path(out_dir) / ".tmp" / str(meta["id"])
        video_path = fetch_video(url, dl_dir)

    # 摘要階段已標出「哪個重點在第幾秒」，就照著抽。沒有 visual_points 的
    # 章節回空清單 —— 那代表模型判斷這段沒有可看的畫面。只有在完全沒有
    # visual_points（舊資料、或模型全部回空）時才退回均勻取點，免得整份
    # 文件一張圖都沒有。
    plans = plan_frames_from_points(chapters)
    use_plan = any(plans)
    if not use_plan:
        cue_flags = [_has_visual_cue(c.get("text", "")) for c in chapters]
        counts = allocate_frames(chapters, float(meta.get("duration") or 0),
                                 cue_flags=cue_flags)
    else:
        counts = [len(p) for p in plans]

    chapter_frames: list[list[Path]] = []
    for i, (chapter, n) in enumerate(zip(chapters, counts)):
        if n <= 0:
            chapter_frames.append([])
            continue
        if use_plan:
            ts = [t for t, _ in plans[i]]
        else:
            ts = pick_timestamps(chapter, chapter.get("text", ""), count=n)
        # 每章一個子目錄 chNNN：不同章的圖不會因為秒數相同而互相覆蓋。
        raw = extract_frames(video_path, ts, frames_dir / f"ch{i:03d}",
                             root=out_dir)
        # None 在章內過濾。章節索引仍與 counts 對齊，不會位移到別章。
        chapter_frames.append([p for p in raw if p is not None])

    if _opt(opts, "no_describe"):
        return chapter_frames, None

    # 說明直接用摘要階段標的 note：那是「這張圖為什麼值得看」，
    # 與摘要出自同一次理解。再叫視覺模型看圖重新描述一次，會得到
    # 兩套說法（一套對應摘要重點、一套描述畫面），讀者無從判斷哪個才準。
    if use_plan:
        chapter_descriptions = [
            [note for _, note in plans[i]] for i in range(len(plans))
        ]
    else:
        chapter_descriptions = [
            describe_chapter_frames(cf) if cf else [] for cf in chapter_frames
        ]
    return chapter_frames, chapter_descriptions


def run_pipeline(url: str, opts, tmp_dir, out_dir,
                 need_visual: bool, wanted: list[str]) -> dict:
    """從 fetch_meta 到產出的完整流程。

    need_visual 與 wanted 由 main() 判定後傳入，本函式不自行判斷：
    兩處各算一次，就一定會分岔。
      need_visual：要抽幀與描述（見 should_check_vision）
      wanted：要產的格式，只含還缺的；md 一律產。

    回 {"md": Path, "pdf": Path|None, "html": Path|None}。章節為空 → CLIError。
    """
    tmp_dir = Path(tmp_dir)
    out_dir = Path(out_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    meta = fetch_meta(url)
    duration_sec = int(meta.get("duration", 0) or 0)

    check_duration(duration_sec, _opt(opts, "yes", False))

    source = pick_source(meta, prefer=_opt(opts, "lang", "zh-TW"))
    chosen_lang = source.get("lang") or _opt(opts, "lang", "zh-TW")
    # 從標題抽英文專有名詞，給 whisper 當 initial_prompt。標題幾乎一定會
    # 提到主要公司或產品，那正是 ASR 最容易聽錯的部分。
    transcript, _provenance = acquire_transcript(
        source, url, chosen_lang, tmp_dir, _opt(opts, "whisper", False),
        vocabulary=extract_vocabulary(str(meta.get("title", ""))),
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

    results: dict = {"md": None, "pdf": None, "html": None}

    # md 永遠產：先早寫一份（只有文字），抽完幀再用描述覆寫。
    # 抽幀與描述很慢，使用者不必等到最後才拿到文字摘要。
    results["md"] = render_markdown(summary, meta, outdir=out_dir)

    chapter_frames: list[list[Path]] | None = None
    chapter_descriptions: list[list[str]] | None = None
    if need_visual:
        # 傳「已摘要」的章節：visual_points 是摘要階段產生的，抽幀要照它給的
        # 時間點取畫面。傳原始 chapters 會讓 plan_frames_from_points 看到空
        # 清單，整條鏈靜默退回均勻取點 —— 圖與文字就對不上了。
        chapter_frames, chapter_descriptions = _extract_and_describe(
            url, opts, summarized_chapters, meta, out_dir, tmp_dir=tmp_dir)
        # 描述為 None（--no-describe）時不重寫：早寫的那份內容已經正確。
        if chapter_descriptions is not None:
            results["md"] = render_markdown(
                summary, meta, outdir=out_dir,
                chapter_descriptions=chapter_descriptions)

    # 用 wanted 而非請求的全部格式：md 缺、pdf 已存在時，不重渲染既有 pdf。
    # 重渲染會以 frames=None 覆寫既有檔，圖與描述就沒了。
    if "pdf" in wanted:
        results["pdf"] = render_pdf(summary, meta, frames=chapter_frames,
                                    chapter_descriptions=chapter_descriptions,
                                    outdir=out_dir)
    if "html" in wanted:
        results["html"] = render_html(summary, meta, frames=chapter_frames,
                                      chapter_descriptions=chapter_descriptions,
                                      outdir=out_dir)
    return results


def finish_pipeline(url: str, opts, out_dir, video_id: str,
                    md_path: Path, wanted: list[str]) -> dict:
    """md 已存在：補產 wanted 裡的格式（pdf/html），並把畫面描述補進既有 md。

    md_path 與 wanted 由 main() 傳入（check_existing 的結果），這裡不再 glob。
    回 {"md": Path, "pdf": Path|None, "html": Path|None}。

    會重跑前段（fetch_meta → acquire_transcript → split_chapters →
    summarize_all）：抽幀需要 chapters，而既有 md 無法可靠地反解出 chapters。
    whisper 的影片因此會轉錄兩次，是已知代價。

    --no-describe 或 --no-frames 時描述為 None，不重寫既有 md（保留原內容）。
    """
    out_dir = Path(out_dir)
    tmp_dir = out_dir / ".tmp" / video_id
    tmp_dir.mkdir(parents=True, exist_ok=True)

    meta = fetch_meta(url)
    # 與 run_pipeline 相同的時長檢查。漏掉它，補產路徑會繞過 --yes 的確認。
    check_duration(int(meta.get("duration", 0) or 0),
                   bool(_opt(opts, "yes", False)))

    source = pick_source(meta, prefer=_opt(opts, "lang", "zh-TW"))
    chosen_lang = source.get("lang") or _opt(opts, "lang", "zh-TW")
    transcript, provenance = acquire_transcript(
        source, url, chosen_lang, tmp_dir, _opt(opts, "whisper", False)
    )

    chapters = split_chapters(meta, transcript)
    if not chapters:
        raise CLIError("章節為空，無法補產 pdf/html")

    summarized_chapters, overall = summarize_all(chapters, meta, chosen_lang)
    summary = {
        "chapters": summarized_chapters,
        "overall": overall,
        "provenance": provenance,
    }

    chapter_frames, chapter_descriptions = _extract_and_describe(
        url, opts, summarized_chapters, meta, out_dir, tmp_dir=tmp_dir)

    results: dict = {"md": md_path, "pdf": None, "html": None}
    if chapter_descriptions is not None:
        # out_path=md_path：標題若變了，不指定路徑會寫出新檔名，留下舊的那份。
        results["md"] = render_markdown(summary, meta, outdir=out_dir,
                                        out_path=md_path,
                                        chapter_descriptions=chapter_descriptions)
    if "pdf" in wanted:
        results["pdf"] = render_pdf(summary, meta, frames=chapter_frames,
                                    chapter_descriptions=chapter_descriptions,
                                    outdir=out_dir)
    if "html" in wanted:
        results["html"] = render_html(summary, meta, frames=chapter_frames,
                                      chapter_descriptions=chapter_descriptions,
                                      outdir=out_dir)
    return results


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Default output: --output, then $YT_OUTPUT_DIR, then the first entry of the
    # guard's own allowlist. Deriving it from the allowlist (rather than from
    # Path.home()) is what keeps a bare `youtube-summary <url>` from being
    # rejected by enforce_local_only later in main() -- the guard permits
    # writes only inside those roots, so the default has to be one of them.
    #
    # 最後一段 "/output" 不是裝飾：這個工具現在可能就住在上一層
    # （ai_workspace/youtube_summary/yt_summary/），而啟動時會掃 base_dir 底下
    # 有沒有 symlink。少了這一層，掃描會走進自己的 .venv/bin/python3（那是
    # 正常的 venv symlink），於是每次都拒絕啟動。成果與程式碼分開放。
    from .local_guard import ALLOWED_OUTPUT_DIRS

    base_dir = (
        args.output
        or os.environ.get("YT_OUTPUT_DIR")
        or str(Path(ALLOWED_OUTPUT_DIRS[0]) / "youtube_summary" / "output")
    )

    # enforce_local_only 不可包在 try/except Exception 裡，
    # 讓 SystemExit 穿透出去
    # 守門檢查的是實際會用的端點（llm.base_url()，受 YT_LLM_BASE_URL 影響），不是寫死的字串。
    config = {
        "providers": [{"baseUrl": llm.base_url()}],
        "model": {"fallbacks": []},
    }
    enforce_local_only(config, base_dir)

    # 層 2b：啟動時掃 symlink / 硬連結（安全-5）。
    # 放在任何寫入之前：逐點檢查只擋住「寫入那一刻」的那條路徑，
    # 而 ffmpeg/yt-dlp 走的是子程序，不會經過那些檢查。
    reject_symlinks_in_tree(Path(base_dir))

    # 層 3：啟動時掃掉殘留 .tmp
    _sweep_stale_tmp(Path(base_dir))

    # 從 URL 提取 video_id
    m = re.search(r"(?:v=|/)([0-9A-Za-z_-]{11})", args.url)
    if m is None:
        # 不要退化成 "unknown"：check_existing 會 glob "unknown-*.md"，把先前
        # 跑過的非 YouTube 殘檔誤認為「這支已存在」而直接跳過。
        msg = f"無法從 URL 取出 video id：{args.url}"
        record_failure(base_dir, args.url, "unknown", msg, "invalid_url")
        print(msg, file=sys.stderr)
        return 1
    video_id = m.group(1)

    # 逐格式檢查：md/pdf/html 各自判斷，不是只看 md。
    # 只缺 pdf/html 時補產（finish_pipeline），不重跑整條寫入流程。
    formats = parse_formats(args.format)
    found: dict[str, Path]
    missing: list[str]
    if args.force:
        found, missing = {}, list(formats)
    else:
        found, missing = check_existing(base_dir, video_id, formats)
    if not missing:
        print("已完成：" + ", ".join(str(found[f]) for f in formats))
        return 0
    if found:
        print(f"已有：{', '.join(sorted(found))}　補產：{', '.join(missing)}",
              file=sys.stderr)

    opts = {
        "format": formats,
        "no_frames": args.no_frames,
        "no_describe": args.no_describe,
        "force": args.force,
        "yes": args.yes,
        "whisper": args.whisper,
        "lang": args.lang,
    }
    # 視覺流程只由 should_check_vision 判定一次；結果連同 missing 往下傳。
    need_visual = should_check_vision(opts, missing=missing)
    need_text = "md" in missing

    # 成果按「日期/標題」分夾，放在 base_dir 底下：
    #   <base>/2026/12/01/<影片 id>-<slug>/{md,pdf,html}
    # 影片標題要先去 fetch_meta 拿，所以得放在 video_id 之後。
    # 補產（finish_pipeline）時 md 已存在，從它的 parent 反推，避免再打一次 API
    # 之外還可能拿到不同的 slug（標題被作者改過）而分裂成兩個資料夾。
    if need_text:
        meta = fetch_meta(args.url)
        output_dir = make_output_dir(base_dir, meta)
    else:
        # found["md"] 一直有（md 一律產），從它反推實際的 dated 目錄。
        output_dir = str(found["md"].parent)

    # 層 4：磁碟空間檢查（用 output_dir 的 parent，因為 output_dir 可能不存在）
    _check_disk_space(Path(output_dir), required_mb=_REQUIRED_MB)

    # 層 1：中間檔寫進 .tmp/<video_id>
    tmp_root = Path(base_dir) / ".tmp" / video_id
    keep_temp = args.keep_temp

    try:
        if need_visual:
            verify_vision_env()
        if need_text:
            result = run_pipeline(args.url, opts, tmp_root, output_dir,
                                  need_visual=need_visual, wanted=missing)
        else:
            result = finish_pipeline(
                args.url, opts, output_dir, video_id,
                md_path=found["md"],
                wanted=[f for f in formats if f in missing],
            )
    except CLIError as e:
        record_failure(base_dir, args.url, video_id, str(e), e.kind)
        return 1
    except FetchError as e:
        # R2：FetchError 帶有 kind（例如 symlink_escape）。它不繼承 CLIError，
        # 若落到下面的 Exception 分支會被記成 "unknown"，使用者分不出攻擊與未知錯誤。
        record_failure(base_dir, args.url, video_id, str(e), e.kind)
        return 1
    except Exception as e:
        # 寬恕地接住是為了讓 CLI 有友善的結束碼，但 bug 不能被靜默：
        # 沒有 traceback 的話，程式錯誤（KeyError/TypeError）跟環境錯誤
        # （網路逾時）在 failures.jsonl 裡長得一模一樣。
        record_failure(base_dir, args.url, video_id, str(e), "unknown")
        traceback.print_exc()
        return 1
    finally:
        # 層 2：清理 tmp dir（除非 --keep-temp）。frames 分支也走這裡。
        if not keep_temp:
            # 安全-1 追加：清理路徑上任一層是 symlink 就不刪（見 safe_rmtree_within）。
            safe_rmtree_within(tmp_root, base_dir)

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

