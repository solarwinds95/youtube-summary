"""工單 07：端到端測試（spec §9.2）。

**起點是 `summarize_all`，不是靜態 JSON**（使用者裁定 A，2026-12-09）。

為什麼：舊版直接讀 `tests/fixtures/multilang_e2e_summary.json`，那只是
`summarize_all` 的輸出快照。它把 `title` 從 dict 改回 str、把 `body` 改名、
章節順序打亂，測試全部照過 —— 使用者真實流程會壞，測試說沒事。
（H9 審查 2026-12-09 指出這是「假 E2E」。）

現在這條鏈一次走完：
    章節（原始） → summarize_all → 組 summary（與 cli.py:481-485 同三行）
    → translate_summary → render_markdown / render_html / render_pdf

每條 docstring 註明守的突變。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from youtube_summary.langs import needs_translation
from youtube_summary.summarize import summarize_all
from youtube_summary.translate import translate_summary
from youtube_summary.render_md import render_markdown
from youtube_summary.render_html import render_html
from youtube_summary.render_pdf import render_pdf

# 章節輸入：貼近 split_chapters 的真實輸出形狀。
# 手造的是**輸入**（它來自 yt-dlp 與 whisper，CI 不可能重跑）；
# 不手造的是 `summarize_all` 產出的 **summary 形狀** —— 那才是要驗的東西。
RAW_CHAPTERS: list[dict] = [
    {
        "index": 1,
        "title": "開場與全球化",
        "start": 0.0,
        "end": 220.0,
        "text": "台積電創辦人張忠謀談全球化。",
        "text_timed": "[00:00:00] 台積電創辦人張忠謀談全球化。",
        "source": "auto",
    },
    {
        "index": 2,
        "title": "美國製造的成本",
        "start": 220.0,
        "end": 440.0,
        "text": "在美國製造晶片成本可能貴一倍。",
        "text_timed": "[00:03:40] 在美國製造晶片成本可能貴一倍。",
        "source": "auto",
    },
    {
        "index": 3,
        "title": "結論",
        "start": 440.0,
        "end": 676.0,
        "text": "全球化在晶片業已經死了。",
        "text_timed": "[00:07:20] 全球化在晶片業已經死了。",
        "source": "auto",
    },
]

ZH_BODIES = {
    1: "第一章談台積電與全球化背景。",
    2: "第二章談美國製造晶片的成本。",
    3: "第三章給出全球化已死的結論。",
}
ZH_OVERALL = "這支影片討論全球化在晶片業的終結。"


class FakeLLM:
    """確定性替身：依序回傳 responses，記錄每個 prompt。

    兩個階段共用同一個實例：summarize_all（N 章 + 1 overall）先跑，
    translate_summary 後跑。
    """

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.calls.append(prompt)
        if not self.responses:
            raise AssertionError(
                f"FakeLLM 沒有更多回應了（已收到 {len(self.calls)} 個 prompt）。"
                f"最後一個 prompt 開頭：{prompt[:80]!r}"
            )
        return self.responses.pop(0)


def _zh_summary_response(n: int) -> str:
    """summarize_chapter 期待的格式：JSON 物件只有 summary 欄位。"""
    return json.dumps({"summary": ZH_BODIES[n]}, ensure_ascii=False)


def _chapter_translation(target: str, n: int) -> str:
    """translate 的章節回應（TITLE/BODY/END 分隔符）。"""
    return (
        f"<<<TITLE>>>\nChapter {n} title ({target})\n"
        f"<<<BODY>>>\nChapter {n} body in {target}.\n<<<END>>>"
    )


def _overall_translation(target: str) -> str:
    return f"Overall summary in {target}."


def _responses(n_chapters: int, out_langs: list[str]) -> list[str]:
    """依 summarize_all → translate_summary 的實際呼叫順序建回應。

    翻譯目標的判定必須呼叫**真正的** `needs_translation`，不能自己寫
    `t != "zh-TW"`。舊版就是這樣寫的，於是 `needs_translation` 的行為
    改變時，測試的回應序列會跟著錯、掩蓋真實行為。
    """
    targets = [t for t in out_langs if needs_translation("zh", t)]

    responses: list[str] = []
    # 階段 1：summarize_all（每章一次，再 overall 一次）
    for i in range(1, n_chapters + 1):
        responses.append(_zh_summary_response(i))
    responses.append(ZH_OVERALL)
    # 階段 2：translate_summary（每個 target 的 overall，再每章 × 每 target）
    for t in targets:
        responses.append(_overall_translation(t))
    for i in range(1, n_chapters + 1):
        for t in targets:
            responses.append(_chapter_translation(t, i))
    return responses


def _expected_calls(n_chapters: int, src_lang: str, out_langs: list[str]) -> int:
    targets = [t for t in out_langs if needs_translation(src_lang, t)]
    return n_chapters + 1 + len(targets) + n_chapters * len(targets)


def _meta() -> dict:
    return {
        "id": "vid-e2e",
        "title": "E2E 測試影片",
        "url": "https://www.youtube.com/watch?v=vid-e2e",
        "channel": "測試頻道",
        "duration": 676.0,
        "chapter_count": len(RAW_CHAPTERS),
        "provenance_label": "自動字幕（whisper）",
    }


def _pipeline(src_lang: str, out_langs: list[str]):
    """跑完整鏈：summarize_all → 組 summary → translate → 三個 renderer。

    回傳 (summary, fake)。summary 的組法必須與 cli.py:481-485 一致，
    否則 E2E 驗到的管線與使用者實際跑的不同。
    """
    n = len(RAW_CHAPTERS)
    fake = FakeLLM(_responses(n, out_langs))

    # max_workers=1 是硬需求：>1 時 ThreadPoolExecutor 的完成順序不確定，
    # FakeLLM 依序取回應就會錯位，測試變 flaky。
    summarized, overall = summarize_all(
        RAW_CHAPTERS, _meta(), src_lang, llm_call=fake, max_workers=1
    )

    # ↓↓ 這三行必須與 cli.py 的組裝逐字一致
    summary = {
        "chapters": summarized,
        "overall": {"zh-TW": overall},
        "provenance": "auto",
    }
    translate_summary(summary, src_lang, out_langs, llm_call=fake)

    expect = _expected_calls(n, src_lang, out_langs)
    assert len(fake.calls) == expect, (
        f"LLM 呼叫次數不符：預期 {expect}，實際 {len(fake.calls)}"
    )
    return summary, fake


def _render_all(summary: dict, out_langs: list[str], tmp_path: Path):
    md = render_markdown(summary, _meta(), outdir=tmp_path, langs=out_langs)
    html = render_html(summary, _meta(), outdir=tmp_path, langs=out_langs)
    pdf = render_pdf(summary, _meta(), outdir=tmp_path, langs=out_langs)
    return (
        md.read_text(encoding="utf-8"),
        html.read_text(encoding="utf-8"),
        pdf,
    )


def _pdftotext(pdf_path: Path) -> str:
    return subprocess.run(
        ["pdftotext", str(pdf_path), "-"],
        capture_output=True, text=True, check=True,
    ).stdout


# ── 契約：summarize_all 的輸出形狀 ────────────────────────


def test_summarize_all_output_shape(tmp_path):
    """`summarize_all` 的輸出必須是 title/body 皆為 dict，且欄位齊全。

    守的突變：
    - `summarize_chapter` 的 `result["title"] = {"zh-TW": ...}` 改成裸字串
      → 下面的 isinstance 斷言紅
    - `summarize_chapter` 的 `result["body"] = {"zh-TW": zh}` 改成裸字串 → 紅
    - `result = dict(chapter)` 改成 `result = {}` 弄丟 start/end/text_timed → 紅
    - 章節順序被 `indexed` 排序弄錯 → 紅

    這是舊版「只讀靜態 JSON」根本驗不到的部分。
    """
    summary, _ = _pipeline("zh", ["zh-TW"])
    chapters = summary["chapters"]

    assert len(chapters) == len(RAW_CHAPTERS)
    assert [c["index"] for c in chapters] == [1, 2, 3], "章節順序被打亂"

    for i, ch in enumerate(chapters, 1):
        assert isinstance(ch["title"], dict), f"章節 {i} 的 title 不是 dict"
        assert isinstance(ch["body"], dict), f"章節 {i} 的 body 不是 dict"
        assert ch["title"]["zh-TW"] == RAW_CHAPTERS[i - 1]["title"]
        assert ch["body"]["zh-TW"] == ZH_BODIES[i]
        # dict(chapter) 保留的原始欄位
        for key in ("start", "end", "text_timed", "source"):
            assert key in ch, f"章節 {i} 丟失 {key}"

    assert summary["overall"]["zh-TW"] == ZH_OVERALL


# ── §9.2 第 1 條：預設 zh-TW，不翻譯 ──────────────────────


def test_e2e_default_out_lang_zh_tw_renders_no_translation(tmp_path):
    """D10：out_langs=["zh-TW"] 時翻譯呼叫必須為 0，MD 與 HTML 無譯文段。

    PDF 不在此斷言：pdftotext 對「沒有譯文」的偵測不可靠（文字可能來自
    其他段），要驗的是「有譯文」那條（test_e2e_zh_to_en_de_three_way）。

    守的突變：`needs_translation(src, "zh-TW")` 若被改成回 True，
    就會多出 N+1 次 LLM 呼叫並產出譯文段；本測試必紅。
    """
    summary, fake = _pipeline("zh", ["zh-TW"])

    # 只有 summarize：N 章 + 1 overall，一次翻譯都沒有
    assert len(fake.calls) == len(RAW_CHAPTERS) + 1

    md, html, _ = _render_all(summary, ["zh-TW"], tmp_path)
    assert "**English** —" not in md
    assert 'class="translation"' not in html


# ── §9.2 第 2 條：zh → en, de 三語並列 ──────────────────


def test_e2e_zh_to_en_de_three_way(tmp_path):
    """src_lang="zh"、out_langs=["zh-TW","en","de"]。

    守的突變：拿掉 MD 章節譯文、拿掉 PDF 英文譯文、HTML `.translation`
    數量不符章節 × 語言，皆應失敗。

    注意：「**English** —」在「摘要」段也會出現（多語摘要），只斷言它
    會漏掉章節段。所以下面逐章比對 `Chapter {i} body in {lang}.`。
    """
    out_langs = ["zh-TW", "en", "de"]
    summary, _ = _pipeline("zh", out_langs)
    md, html, pdf_path = _render_all(summary, out_langs, tmp_path)

    # 章節標題必須是**官方標題原樣**（不是自動編號「第一章」）。
    #
    # 舊版寫 `assert "第一章" in md or "開場與全球化" in md` —— OR 斷言，
    # 任一命中即過，等於兩件事都沒驗（H11 2026-12-09 指出）。
    #
    # 修成逐章比對「### NN. 標題」時仍被殺不死：`## 逐字稿` 附錄也用
    # `### NN. 標題` 重印一次，標題被覆蓋時附錄仍命中（實測 SURVIVED）。
    # 所以必須**只看章節段**（`## 章節` 之後、`## 逐字稿` 之前）。
    chapters_sec = md.split("## 逐字稿")[0]
    for i, raw in enumerate(RAW_CHAPTERS, 1):
        expect = f"### {i:02d}. {raw['title']}　`"
        assert expect in chapters_sec, (
            f"章節段缺官方標題（第 {i} 章）：預期 {expect!r}\n"
            f"實際章節段標題：{[ln for ln in chapters_sec.splitlines() if ln.startswith('### ')]}"
        )
    assert "### 01. 第 1 章" not in chapters_sec, "標題被自動編號覆蓋"

    first_en = md.index("**English** —")
    first_de = md.index("**Deutsch** —")
    assert first_en < first_de, "譯文順序應依 out_langs：en 在 de 前"

    # 每個章節 × 每個非主語言 = 3 章 × 2 語言 = 6 個 .translation
    n_chapters = len(RAW_CHAPTERS)
    n_other = len(out_langs) - 1
    actual = html.count('class="translation"')
    assert actual == n_chapters * n_other, (
        f"應為 {n_chapters}章 × {n_other}語言 = {n_chapters * n_other}，實際 {actual}"
    )

    for i in range(1, n_chapters + 1):
        for t in ("en", "de"):
            body = f"Chapter {i} body in {t}."
            assert body in md, f"MD 缺章節 {i} 的 {t} 正文"
            assert body in html, f"HTML 缺章節 {i} 的 {t} 正文"

    txt = _pdftotext(pdf_path)
    for i in range(1, n_chapters + 1):
        assert f"Chapter {i} body in en." in txt, f"PDF 缺章節 {i} 的英文正文"


# ── §9.2 第 3 條：en 來源不翻譯 zh-TW ────────────────────


def test_e2e_en_source_does_not_translate_zh_tw(tmp_path):
    """src_lang="en"、out_langs=["en","zh-TW"]：zh-TW 是「呈現語言」不是目標。

    守的突變：`needs_translation` 對 (en, zh-TW) 回 True → 多一次呼叫、紅。
    """
    out_langs = ["en", "zh-TW"]
    main_is_zh = needs_translation("en", out_langs[0])
    summary, fake = _pipeline("en", out_langs)

    # 依 needs_translation 的實際行為推導，不寫死。
    expected = len(RAW_CHAPTERS) + 1
    if main_is_zh:
        expected += 1 + len(RAW_CHAPTERS)
    assert len(fake.calls) == expected, (
        f"預期 {expected}，實際 {len(fake.calls)}；"
        f"needs_translation('en','en') == {main_is_zh}"
    )

    md, _, _ = _render_all(summary, out_langs, tmp_path)
    assert "**English** —" not in md, "zh-TW 不該被當成翻譯目標"


# ── §9.2 第 4 條：zh-CN 來源 → zh-TW 一躍 ────────────────


def test_e2e_zh_cn_one_hop(tmp_path):
    """src_lang="zh-CN"、out_langs=["zh-TW"]：一次翻譯，不繞道。

    守的突變：`needs_translation("zh-CN", "zh-TW")` 被改成經 zh 兩跳 → 紅。
    """
    out_langs = ["zh-TW"]
    summary, fake = _pipeline("zh-CN", out_langs)

    # zh-TW 永遠不是翻譯目標 → 只有 summarize（N 章 + 1 overall）
    assert len(fake.calls) == len(RAW_CHAPTERS) + 1

    md, _, _ = _render_all(summary, out_langs, tmp_path)
    assert ZH_OVERALL in md, "整體摘要必須原樣出現（zh-CN 來源不繞道）"
