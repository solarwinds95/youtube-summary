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

# 磁碟空間需求的計算基準（2026-12-04 改）。
# 原本是固定 5000 MB，對短影片太寬鬆、對長影片可能不夠。
# 實測中間檔峰值（16 kHz mono PCM + 切段各一份 + 原始下載）：
#   11.7 分 ≈ 54 MB、99 分 ≈ 455 MB、148 分 ≈ 681 MB、3 小時 ≈ 828 MB
# 取「每秒音訊 → 約 0.1 MB 中間檔」再乘 2 當安全係數，並保留 500 MB 下限。
_REQUIRED_MB = 500
_REQUIRED_MB_PER_SEC = 0.1
_REQUIRED_MB_CEILING = 8000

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
    parser.add_argument("--no-describe", dest="no_describe", action="store_true",
                        help="不呼叫視覺模型描述畫面")
    parser.add_argument("--whisper", dest="whisper", action="store_true",
                        help="強制用本地轉錄（忽略現有字幕）")
    parser.add_argument("--source-lang", dest="source_lang", default=None,
                        help="來源語言（zh,en,de,fr,nl,ja,ko）；不給＝自動偵測字幕軌")
    parser.add_argument("--lang", dest="lang", default=None,
                        help="給定即嚴格：只選該語言字幕軌，不退他語；不給＝自動（metadata 繁化仍用 zh-TW）")
    parser.add_argument(
        "--out-lang", dest="out_lang", default="zh-TW",
        help="輸出語言，逗號分隔，順序即呈現順序；第一個為主語言。"
             "可用：zh-TW,zh-CN,en,de,fr,nl,ja,ko（預設 zh-TW，不翻譯）",
    )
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




def _required_mb_for(duration_sec: float) -> int:
    """依影片長度估算所需的暫存空間（MB）。

    實測中間檔峰值：
      11.7 分 → 54 MB、99 分 → 455 MB、148 分 → 681 MB、3 小時 → 828 MB
    約每秒 0.1 MB。乘 2 當安全係數（磁碟同時可能有其他暫存），
    下限 500 MB（短影片不因公式變成個位數），上限 8000 MB。
    """
    by_duration = int(duration_sec * _REQUIRED_MB_PER_SEC * 2)
    return max(_REQUIRED_MB, min(by_duration, _REQUIRED_MB_CEILING))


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


def _clear_video_stale_tmp(output_dir: Path, video_id: str,
                           max_age_hours: float = _STALE_TMP_HOURS) -> None:
    """刪掉 output_dir/.tmp/<video_id>/ 這個「目錄」（不是內容）中夠舊的部分。

    為什麼只刪內容、保留目錄：使用者要求「失敗後可以重試，不用重新下載」。
    下載好的音檔／字幕放在 .tmp/<video_id>/ 裡，重試時直接沿用；只有超過
    max_age_hours 的才算殘留，該清。

    與 _sweep_stale_tmp 的分工：
      _sweep_stale_tmp        → 全域、掃 .tmp/<任一影片>/，清整個目錄
      _clear_video_stale_tmp  → 本支影片、只清目錄裡太舊的檔案，
                                目錄本身保留（供重試沿用）

    .tmp 或 <video_id> 是 symlink 時整段跳過，理由同 _sweep_stale_tmp：
    is_dir() 會跟隨 symlink，之後的 iterdir/unlink 就會動到外部目錄。
    """
    tmp_root = output_dir / ".tmp"
    if tmp_root.is_symlink():
        return
    target = tmp_root / video_id
    if target.is_symlink() or not target.is_dir():
        return
    cutoff = time.time() - max_age_hours * 3600
    for entry in target.iterdir():
        try:
            if entry.stat().st_mtime >= cutoff:
                continue        # 還新，可能是上次失敗留下的可重用檔案
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
        except OSError:
            continue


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


from .fetch import fetch_audio, fetch_meta, fetch_subs
from .vtt import parse_vtt, pick_source, to_taiwan
from .langs import (
    map_track_lang,
    resolve_explicit_source,
    parse_out_langs,
    validate_out_langs,
    needs_translation,
)
from .translate import translate_summary
from .transcribe import extract_vocabulary, transcribe_detect
from .chapters import split_chapters
from . import progress
from .render_common import is_chinese_lang
from .summarize import summarize_all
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


def _to_taiwan_transcript(transcript: list[dict], lang: str) -> list[dict]:
    """把逐字稿每段轉成台灣繁體。中文來源一律轉，不看語言標籤。

    為什麼字幕路線需要這一步：whisper 路線在 transcribe.py 內就呼叫
    to_taiwan()，但字幕路線（manual / auto）直接 parse_vtt 之後回傳，
    整條路沒有任何轉換。結果是簡體字幕的影片，章節標題、摘要、逐字稿
    全是簡體，而 whisper 的同一支影片是繁體 —— 兩條路線行為不一致。

    2026-12-03 使用者要求「標題可以改繁體中文嗎」，根因就是這裡。

    為什麼不信 lang 標籤（2026-12-03 實測）：影片 7dFc67U5fRY 的字幕被
    YouTube 標成 zh-Hant，內容卻是簡體「全球资本抛弃印尼」。作者標籤
    不可靠，照標籤跳過就等於漏轉。

    為什麼無條件轉是安全的（實測 opencc s2twp）：
      这是简体中文的测试。    → 這是簡體中文的測試。（轉繁）
      這是一個繁體中文的測試。 → 原樣不變（idempotent）
      軟件 硬件 資料庫         → 軟體 硬體 資料庫（字形與台灣用詞都轉）
    對已是繁體的輸入再跑一次無害；只有簡體輸入會被改動。

    非中文來源（en / ja / de…）仍原樣回傳：s2twp 是簡→繁，英文丟進去
    雖然原樣出來，但沒必要多跑一次 subprocess。

    逐段轉而不是整份轉：保留每段的時間軸結構，不必事後重新對齊。
    """
    if not is_chinese_lang(lang):
        return transcript
    return [dict(seg, text=to_taiwan(seg["text"], lang)) for seg in transcript]


def _to_taiwan_meta(meta: dict, lang: str) -> dict:
    """把 meta 的標題與章節標題轉成台灣繁體。

    逐字稿在 _to_taiwan_transcript 轉過了，但 meta 是另一條路：它來自
    yt-dlp，完全不經過 to_taiwan。不轉的話，檔名與章節標題仍是簡體，
    內文是繁體，同一份文件兩種字形。

    同樣不信 lang 標籤，理由與 _to_taiwan_transcript 相同（該影片標成
    zh-Hant 但內容是簡體）。opencc s2twp 對繁體輸入 idempotent，
    無條件轉不會弄壞已正確的標題。
    """
    if not is_chinese_lang(lang):
        return meta
    out = dict(meta)
    if out.get("title"):
        out["title"] = to_taiwan(str(out["title"]), lang)
    chapters = out.get("chapters")
    if isinstance(chapters, list):
        out["chapters"] = [
            dict(c, title=to_taiwan(str(c.get("title", "")), lang))
            if isinstance(c, dict) else c
            for c in chapters
        ]
    return out


def _title_to_taiwan(meta: dict, out_langs: list[str]) -> dict:
    """Title traditional Chinese only when main language is zh-TW; otherwise return as-is (round3 ruling A)."""
    if out_langs and out_langs[0] == "zh-TW":
        return _to_taiwan_meta(meta, "zh-TW")
    return meta


def acquire_transcript(source, url: str, lang: str, workdir, whisper: bool,
                       vocabulary: list[str] | None = None,
                       source_lang: str | None = None):
    """依 source["kind"] 取得逐字稿，回 (transcript, provenance, src_lang)。

    src_lang 的來源：
      - whisper 路線：transcribe_detect 回傳的偵測值（若使用者明給 source_lang，優先）
      - 字幕路線：map_track_lang(lang)（寬鬆，未知 → "other"）

    vocabulary 只在走 whisper 時有用：那是從影片標題抽出來的英文專有名詞，
    餵給 whisper 的 initial_prompt 用。字幕來源不需要（YouTube 的字幕
    已經是人工或自動上架的成品，不經過我們的 ASR）。
    """
    if whisper:
        audio = fetch_audio(url, Path(workdir))
        transcript, detected = transcribe_detect(
            audio, Path(workdir), vocabulary=vocabulary, language=source_lang
        )
        return transcript, "whisper", (source_lang or detected or "auto")

    kind = source.get("kind")
    if kind in ("manual", "auto"):
        vtt_path = fetch_subs(url, lang, auto=(kind == "auto"), outdir=Path(workdir))
        # fetch_subs 的契約（fetch.py 的 docstring）：
        #   成功 → Path；該語言沒有軌 → None；真失敗（網路/年齡/地區）→ FetchError。
        # pick_source 說這條軌存在，fetch_subs 卻說沒有 → 兩者矛盾，不可靜默吞掉。
        if vtt_path is None:
            raise CLIError(
                f"字幕軌 {lang!r}（{kind}）存在但下載失敗：fetch_subs 回 None"
            )
        text = vtt_path.read_text(encoding="utf-8")
        transcript = parse_vtt(text)
        if transcript:
            return _to_taiwan_transcript(transcript, lang), kind, map_track_lang(lang)
        # 0 段有兩種可能：
        #   (a) 內容根本不是 VTT（實測：URL 回 HLS 播放清單 #EXTM3U 或 HTML 錯誤頁）
        #       → 這是壞軌，退 whisper 才有機會成功
        #   (b) 內容是合法 VTT 但沒有 cue（影片無語音）→ 真實的空結果，
        #       退 whisper 也是空，只會多花時間
        # 只有 (a) 值得退。parse_vtt 認得的檔頭是 "WEBVTT"。
        if not text.lstrip().startswith("WEBVTT"):
            audio = fetch_audio(url, Path(workdir))
            transcript, detected = transcribe_detect(
                audio, Path(workdir), vocabulary=vocabulary, language=source_lang
            )
            return transcript, "whisper", (source_lang or detected or "auto")
        return _to_taiwan_transcript(transcript, lang), kind, map_track_lang(lang)

    if kind == "whisper":
        audio = fetch_audio(url, Path(workdir))
        transcript, detected = transcribe_detect(
            audio, Path(workdir), vocabulary=vocabulary, language=source_lang
        )
        return transcript, "whisper", (source_lang or detected or "auto")

    raise CLIError(f"不支援的字幕來源：{kind}")


def _opt(opts, key: str, default=None):
    """opts 可能是 dict（main 與測試）或帶屬性的物件；兩種都讀。"""
    if isinstance(opts, dict):
        return opts.get(key, default)
    return getattr(opts, key, default)



def run_pipeline(url: str, opts, tmp_dir, out_dir,
                 wanted: list[str]) -> dict:
    """從 fetch_meta 到產出的完整流程。

    wanted：要產的格式，只含還缺的；md 一律產。

    回 {"md": Path, "pdf": Path|None, "html": Path|None}。章節為空 → CLIError。
    """
    tmp_dir = Path(tmp_dir)
    out_dir = Path(out_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    progress.start(6)

    progress.emit("取得影片資訊")
    meta = fetch_meta(url)
    duration_sec = int(meta.get("duration", 0) or 0)
    progress.note(f"{meta.get('title', '')[:40]}　{duration_sec/60:.1f} 分")

    check_duration(duration_sec, _opt(opts, "yes", False))

    source = pick_source(meta, source_lang=_opt(opts, "source_lang", None))
    source_lang_opt = _opt(opts, "source_lang", None)
    # track 名與語言碼是兩個層次（使用者 2026-12-07 裁定）：
    #   track_lang  = "ko-orig" / "zh-Hans" / "de"  → yt-dlp 的 --sub-lang 要這個
    #   source_code = "ko" / "zh" / "de"             → OpenCC 與摘要要這個
    # 先前兩者共用 chosen_lang，等於把 track 名餵給 OpenCC 的語言判斷。
    out_langs = parse_out_langs(_opt(opts, "out_lang", "zh-TW"))
    if source_lang_opt and not source.get("lang"):
        track_lang = ""
        source_code = source_lang_opt
    else:
        track_lang = source.get("lang") or _opt(opts, "lang", None) or "zh-TW"
        source_code = map_track_lang(track_lang)
    meta = _title_to_taiwan(meta, out_langs)

    kind = source.get("kind", "")
    progress.emit(
        "下載字幕" if kind in ("manual", "auto") else "下載音檔並轉錄（whisper）"
    )
    # 從標題抽英文專有名詞，給 whisper 當 initial_prompt。標題幾乎一定會
    # 提到主要公司或產品，那正是 ASR 最容易聽錯的部分。
    transcript, _provenance, _src_lang = acquire_transcript(
        source, url, track_lang, tmp_dir, _opt(opts, "whisper", False),
        vocabulary=extract_vocabulary(str(meta.get("title", ""))),
        source_lang=_opt(opts, "source_lang", None),
    )
    progress.note(f"{len(transcript)} 段逐字稿")

    progress.emit("切分章節")
    chapters = split_chapters(meta, transcript, lang=source_code)
    if not chapters:
        raise CLIError("章節為空，無法產出摘要")
    progress.note(f"{len(chapters)} 章")

    progress.emit(f"產生摘要（{len(chapters)} 章 + 整體總結）")
    summarized_chapters, overall = summarize_all(chapters, meta, source_code)
    summary = {
        "chapters": summarized_chapters,
        "overall": {"zh-TW": overall},
        "provenance": _provenance,
    }
    if any(needs_translation(source_code, t) for t in out_langs):
        translate_summary(summary, source_code, out_langs)

    results: dict = {"md": None, "pdf": None, "html": None}

    progress.emit("渲染 Markdown")
    results["md"] = render_markdown(summary, meta, outdir=out_dir, langs=out_langs)

    # 用 wanted 而非請求的全部格式：md 缺、pdf 已存在時，不重渲染既有 pdf。
    if "pdf" in wanted:
        progress.emit("渲染 PDF")
        results["pdf"] = render_pdf(summary, meta, outdir=out_dir, langs=out_langs)
    if "html" in wanted:
        progress.emit("渲染 HTML")
        results["html"] = render_html(summary, meta, outdir=out_dir, langs=out_langs)
    progress.done()
    return results


def finish_pipeline(url: str, opts, out_dir, video_id: str,
                    md_path: Path, wanted: list[str]) -> dict:
    """md 已存在：補產 wanted 裡的格式（pdf/html）。

    md_path 與 wanted 由 main() 傳入（check_existing 的結果），這裡不再 glob。
    回 {"md": Path, "pdf": Path|None, "html": Path|None}。

    會重跑前段（fetch_meta → acquire_transcript → split_chapters →
    summarize_all）：既有 md 無法可靠地反解出 chapters。
    whisper 的影片因此會轉錄兩次，是已知代價。

    --no-describe 時描述為 None，不重寫既有 md（保留原內容）。
    """
    out_dir = Path(out_dir)
    tmp_dir = out_dir / ".tmp" / video_id
    tmp_dir.mkdir(parents=True, exist_ok=True)

    meta = fetch_meta(url)
    # 與 run_pipeline 相同的時長檢查。漏掉它，補產路徑會繞過 --yes 的確認。
    check_duration(int(meta.get("duration", 0) or 0),
                   bool(_opt(opts, "yes", False)))

    source = pick_source(meta, source_lang=_opt(opts, "source_lang", None))
    source_lang_opt = _opt(opts, "source_lang", None)
    # track 名與語言碼是兩個層次（使用者 2026-12-07 裁定）：
    #   track_lang  = "ko-orig" / "zh-Hans" / "de"  → yt-dlp 的 --sub-lang 要這個
    #   source_code = "ko" / "zh" / "de"             → OpenCC 與摘要要這個
    # 先前兩者共用 chosen_lang，等於把 track 名餵給 OpenCC 的語言判斷。
    out_langs = parse_out_langs(_opt(opts, "out_lang", "zh-TW"))
    if source_lang_opt and not source.get("lang"):
        track_lang = ""
        source_code = source_lang_opt
    else:
        track_lang = source.get("lang") or _opt(opts, "lang", None) or "zh-TW"
        source_code = map_track_lang(track_lang)
    meta = _title_to_taiwan(meta, out_langs)
    transcript, provenance, _src_lang = acquire_transcript(
        source, url, track_lang, tmp_dir, _opt(opts, "whisper", False),
        source_lang=_opt(opts, "source_lang", None),
    )

    chapters = split_chapters(meta, transcript, lang=source_code)
    if not chapters:
        raise CLIError("章節為空，無法補產 pdf/html")

    summarized_chapters, overall = summarize_all(chapters, meta, source_code)
    summary = {
        "chapters": summarized_chapters,
        "overall": {"zh-TW": overall},
        "provenance": provenance,
    }
    if any(needs_translation(source_code, t) for t in out_langs):
        translate_summary(summary, source_code, out_langs)


    results: dict = {"md": md_path, "pdf": None, "html": None}

    if "pdf" in wanted:
        results["pdf"] = render_pdf(summary, meta, outdir=out_dir, langs=out_langs)
    if "html" in wanted:
        results["html"] = render_html(summary, meta, outdir=out_dir, langs=out_langs)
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

    # 層 3b：開工前清掉「這支影片」.tmp 裡超過 24 小時的殘留（2026-12-03）。
    # 層 3 的 _sweep_stale_tmp 清的是整個 .tmp/<影片>/ 目錄；這一層保留目錄，
    # 只清太舊的檔案 —— 使用者要求「失敗後可以重試，不用重新下載」，
    # 24 小時內下載好的音檔／字幕要留著給重試用。
    _clear_video_stale_tmp(Path(base_dir), video_id)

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

    # 在碰網路之前先正規化 --source-lang（spec §7.2）：
    #   zh / zh-TW / zh-Hant → "zh"；不支援者（如 es）→ CLIError。
    # 放在 opts 組裝前，所以後面 fetch_meta 永遠拿到已正規化的值。
    # 這行在大 try 之外，必須自己接住 CLIError，否則使用者看到 traceback
    # 而不是「不支援的來源語言：es（可用：…）」。
    try:
        explicit_source_lang = resolve_explicit_source(
            getattr(args, "source_lang", None), getattr(args, "lang", None)
        )
    except CLIError as exc:
        record_failure(base_dir, args.url, video_id, str(exc), exc.kind)
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1

    opts = {
        "format": formats,
        "no_describe": args.no_describe,
        "force": args.force,
        "yes": args.yes,
        "whisper": args.whisper,
        "lang": args.lang,
        "source_lang": explicit_source_lang,
        "out_lang": args.out_lang,
    }
    # §7.2: validate output languages before any LLM call
    out_langs = parse_out_langs(_opt(opts, "out_lang", "zh-TW"))
    try:
        validate_out_langs(out_langs)
    except CLIError as exc:
        record_failure(base_dir, args.url, video_id, str(exc), exc.kind)
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1
    if len(out_langs) > 1:
        print(
            "提示：多語輸出會增加 LLM 呼叫次數；建議先確認已載入適合的模型。",
            file=sys.stderr,
        )

    need_text = "md" in missing

    # 成果按「日期/標題」分夾，放在 base_dir 底下：
    #   <base>/2026/12/01/<影片 id>-<slug>/{md,pdf,html}
    # 影片標題要先去 fetch_meta 拿，所以得放在 video_id 之後。
    # 補產（finish_pipeline）時 md 已存在，從它的 parent 反推，避免再打一次 API
    # 之外還可能拿到不同的 slug（標題被作者改過）而分裂成兩個資料夾。
    meta_for_check: dict = {}
    if need_text:
        meta_for_check = fetch_meta(args.url)
        output_dir = make_output_dir(base_dir, meta_for_check)
    else:
        # found["md"] 一直有（md 一律產），從它反推實際的 dated 目錄。
        output_dir = str(found["md"].parent)

    # 磁碟需求依影片長度算（2026-12-04）。補產路徑（else）沒有 meta，
    # 用 0 讓它退回下限 500 MB —— 那條路徑只補 pdf/html，不需要音檔。
    duration_for_check = float(meta_for_check.get("duration", 0) or 0)

    # 層 4：磁碟空間檢查（用 output_dir 的 parent，因為 output_dir 可能不存在）。
    # 需求依影片長度算（2026-12-04）：固定 5000 MB 對 3 小時影片偏緊。
    _check_disk_space(Path(output_dir),
                      required_mb=_required_mb_for(duration_for_check))

    # 層 1：中間檔寫進 .tmp/<video_id>
    tmp_root = Path(base_dir) / ".tmp" / video_id
    keep_temp = args.keep_temp

    succeeded = False
    try:
        if need_text:
            result = run_pipeline(args.url, opts, tmp_root, output_dir,
                                  wanted=missing)
        else:
            result = finish_pipeline(
                args.url, opts, output_dir, video_id,
                md_path=found["md"],
                wanted=[f for f in formats if f in missing],
            )
        # 關鍵：在 try 內設定，finally 才看得到成功狀態。
        # 放在 try 外面（finally 之後）就太晚了 —— 那時刪除判斷已經跑過。
        succeeded = True
    except CLIError as e:
        record_failure(base_dir, args.url, video_id, str(e), e.kind)
        # 也要印出來（2026-12-05）。原本只寫進 failures.jsonl，使用者看到的是
        # 「跑了一下、什麼都沒產出、退出碼 1」，而「請加入 --yes 繼續」這種
        # 唯一能告訴他怎麼辦的訊息，藏在他不會去看的 JSONL 裡。
        print(f"錯誤：{e}", file=sys.stderr)
        return 1
    except FetchError as e:
        # R2：FetchError 帶有 kind（例如 symlink_escape）。它不繼承 CLIError，
        # 若落到下面的 Exception 分支會被記成 "unknown"，使用者分不出攻擊與未知錯誤。
        record_failure(base_dir, args.url, video_id, str(e), e.kind)
        print(f"錯誤（{e.kind}）：{e}", file=sys.stderr)
        return 1
    except Exception as e:
        # 寬恕地接住是為了讓 CLI 有友善的結束碼，但 bug 不能被靜默：
        # 沒有 traceback 的話，程式錯誤（KeyError/TypeError）跟環境錯誤
        # （網路逾時）在 failures.jsonl 裡長得一模一樣。
        record_failure(base_dir, args.url, video_id, str(e), "unknown")
        traceback.print_exc()
        return 1
    finally:
        # 層 2：清理 tmp dir。
        #
        # 2026-12-04 使用者定案（方案 A）：
        #   成功 → 全刪（成果已產出，中間檔沒用了）
        #   失敗 → 保留，24 小時內重試可沿用已下載的音檔／字幕，
        #          不必重新跑 yt-dlp + whisper
        #
        # 誰負責清失敗殘留：下次同影片開工前的 _clear_video_stale_tmp()
        # （只刪 mtime 超過 24 小時的內容，目錄本身保留），以及全域的
        # _sweep_stale_tmp()。爆碟風險由 fetch_audio 的 except 已擋掉
        # （失敗不留 500MB 原始下載檔）。--keep-temp 仍然無條件保留。
        if succeeded and not keep_temp:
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

