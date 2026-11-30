"""工單 03 的測試：frame_src 契約 + md 不含圖 + html/pdf 用章節分組。

注意：import 全部放在各測試函式內，不要在檔頂層 import frame_src。
理由：工單未實作時整檔 ImportError，collection 失敗，
分不出「還沒做」與「做錯了」。
"""

from pathlib import Path

import pytest


def test_frame_src_with_video_id_and_chapter():
    """完整路徑：frames/<video_id>/chNNN/<檔名>。

    刻意不用 tmp_path：basetemp 若在 .../frames/ 底下，
    路徑會多一層 frames，測到的就不是這裡要驗的東西。
    """
    from pathlib import Path

    from youtube_summary.render_common import frame_src
    p = Path("/tmp/out") / "frames" / "vid1" / "ch000" / "f1.jpg"
    assert frame_src(p) == "frames/vid1/ch000/f1.jpg"


def test_frame_src_keeps_all_layers_after_frames():
    """frames/ 之後每一層都要保留——防止不同影片互相覆蓋。"""
    from pathlib import Path

    from youtube_summary.render_common import frame_src
    p = Path("/tmp/out") / "frames" / "dQw4w9WgXcQ" / "ch002" / "x.jpg"
    got = frame_src(p)
    assert got == "frames/dQw4w9WgXcQ/ch002/x.jpg", f"實際 {got}"


def test_frame_src_when_video_id_is_literally_frames():
    """video_id 剛好叫 "frames" 時不能吃掉那一層。"""
    from pathlib import Path

    from youtube_summary.render_common import frame_src
    p = Path("/tmp/out") / "frames" / "frames" / "ch000" / "x.jpg"
    got = frame_src(p)
    assert got == "frames/frames/ch000/x.jpg", f"實際 {got}"


def test_frame_src_backward_compatible_without_video_id():
    """舊格式（frames/chNNN/）仍正確。"""
    from pathlib import Path

    from youtube_summary.render_common import frame_src
    p = Path("/tmp/out") / "frames" / "ch000" / "f1.jpg"
    assert frame_src(p) == "frames/ch000/f1.jpg"


def test_frame_src_falls_back_when_no_frames_dir():
    """完全沒有 frames 那層時，退回 frames/<檔名>。"""
    from pathlib import Path

    from youtube_summary.render_common import frame_src
    p = Path("/tmp/out") / "f1.jpg"
    assert frame_src(p) == "frames/f1.jpg"


def test_md_has_no_images(tmp_path):
    """md 不含圖（2026-11-29 使用者裁定）。"""
    from youtube_summary.render_md import render_markdown
    summary = {"chapters": [
        {"index": 0, "title": "A", "start": 0, "end": 10, "zh": "a"},
        {"index": 1, "title": "B", "start": 10, "end": 20, "zh": "b"},
    ]}
    meta = {"id": "x", "title": "t", "duration": 20.0}
    out = render_markdown(summary, meta, outdir=tmp_path)
    text = out.read_text()
    assert "![" not in text, f"md 不該有圖片：{[l for l in text.splitlines() if '![' in l]}"
    assert "frames/" not in text, "md 不該引用任何 frames/ 路徑"


def test_md_signature_has_no_frames():
    """簽章本身也要守住：md 不接受 frames。"""
    import inspect
    from youtube_summary.render_md import render_markdown as rm
    params = list(inspect.signature(rm).parameters)
    assert "frames" not in params, f"render_markdown 不該再有 frames 參數，實際：{params}"


def test_render_markdown_respects_out_path(tmp_path):
    """給了 out_path 就寫那裡，不管標題是什麼。"""
    from youtube_summary.render_md import render_markdown
    summary = {"chapters": [], "overall": "總結",
               "provenance": {"source": "manual", "lang": "zh-TW"}}
    meta = {"id": "vid1", "title": "New Title", "duration": 10.0,
            "webpage_url": "https://youtu.be/x", "uploader": "u"}
    target = tmp_path / "vid1-old-title.md"
    out = render_markdown(summary, meta, outdir=tmp_path, out_path=target)
    assert out == target, f"應回傳 out_path，實際 {out}"
    assert target.exists(), "out_path 沒被寫入"
    assert sorted(p.name for p in tmp_path.glob("*.md")) == ["vid1-old-title.md"]


def test_render_markdown_defaults_to_title_name(tmp_path):
    """沒給 out_path 時，仍用 <id>-<slug>.md。"""
    from youtube_summary.render_md import render_markdown
    summary = {"chapters": [], "overall": "總結",
               "provenance": {"source": "manual", "lang": "zh-TW"}}
    meta = {"id": "vid1", "title": "My Title", "duration": 10.0,
            "webpage_url": "https://youtu.be/x", "uploader": "u"}
    out = render_markdown(summary, meta, outdir=tmp_path)
    assert out.name.startswith("vid1-") and out.suffix == ".md"
    assert out.exists()


def test_split_by_chapter_splits_and_drops_none():
    """扁平按每章張數切開，過濾 None，位置不位移。"""
    from pathlib import Path
    from youtube_summary.cli import _split_by_chapter
    a, b, c = Path("a.jpg"), Path("b.jpg"), Path("c.jpg")
    flat = [a, None, b, c]
    r = _split_by_chapter(flat, [2, 1, 1])
    assert r == [[a], [b], [c]], f"實際 {r}"


def test_split_by_chapter_empty_when_no_frames():
    from youtube_summary.cli import _split_by_chapter
    assert _split_by_chapter([], [3, 3]) == [[], []]

def test_html_takes_first_frame_per_chapter(tmp_path):
    """一章多張圖時，html 只放第一張。

    變異保護：把 `frame = group[0]` 改成 `frame = group`（整組傳下去），
    `frame_src` 會拿到 list 而不是 Path，拋 TypeError。
    若測試只放單張圖的章節，這個變異會存活——因為 group 只有一個元素時，
    `group[0]` 與 `group` 在後續處理上不一定立刻炸。
    這裡刻意給一章兩張，讓差異暴露。
    """
    from youtube_summary.render_html import render_html

    ch0 = tmp_path / "frames" / "vid1" / "ch000"
    ch0.mkdir(parents=True)
    f1, f2 = ch0 / "a.jpg", ch0 / "b.jpg"
    for f in (f1, f2):
        f.write_bytes(b"\xff\xd8\xff\xd9")

    summary = {
        "chapters": [
            {"index": 0, "title": "第一章", "start": 0.0, "end": 10.0,
             "zh": "摘要一", "en": None},
        ],
        "overall": "整體總結",
        "provenance": {"source": "manual", "lang": "zh-TW"},
    }
    meta = {"id": "x", "title": "測試", "duration": 10.0,
            "webpage_url": "https://youtu.be/x", "uploader": "u"}

    out = render_html(summary, meta, frames=[[f1, f2]], outdir=tmp_path)
    text = out.read_text(encoding="utf-8")

    # 精確比對 src 屬性，不用子字串：子字串會被 "x/frames/vid1/..." 這種前綴騙過
    assert 'src="frames/vid1/ch000/a.jpg"' in text, "應該用第一章的第一張"
    assert 'src="frames/vid1/ch000/b.jpg"' not in text, "第二張不該出現"
    assert text.count("<img") == 1, f"且只該 1 張，實際 {text.count('<img')}"


def test_frame_src_with_root_ignores_ancestor_named_frames(tmp_path):
    """root 參數讓祖先目錄也叫 frames 時不會抓錯層。

    沒有 root 時 frame_src 找「第一個 frames」，若祖先剛好叫 frames 就抓錯：
        /tmp/frames/abc/out/frames/vid1/ch000/x.jpg
        -> frames/abc/out/frames/vid1/ch000/x.jpg   （錯）
    給了 root 就相對 root 算，正確得到 frames/vid1/ch000/x.jpg。

    這是 pytest tmp_path 放在 a/frames/ 底下時 5 個測試會壞的同一個 bug。
    """
    from youtube_summary.render_common import frame_src

    root = tmp_path / "frames" / "ancestor" / "out"
    p = root / "frames" / "vid1" / "ch000" / "x.jpg"
    p.parent.mkdir(parents=True)

    assert frame_src(p, root) == "frames/vid1/ch000/x.jpg"
    # 對照：不給 root 時會抓錯（證明這條測試真的在守 root 參數）
    assert frame_src(p) != "frames/vid1/ch000/x.jpg"


def test_frame_src_with_root_and_video_id_frames(tmp_path):
    """root + video_id 也叫 frames，兩層都不能吃。"""
    from youtube_summary.render_common import frame_src

    root = tmp_path
    p = root / "frames" / "frames" / "ch000" / "x.jpg"
    p.parent.mkdir(parents=True)

    assert frame_src(p, root) == "frames/frames/ch000/x.jpg"


def test_html_uses_root_for_frame_src(tmp_path):
    """render_html 要把 outdir 傳給 frame_src，祖先叫 frames 時才不會錯。"""
    from youtube_summary.render_html import render_html

    outdir = tmp_path / "frames" / "ancestor" / "out"
    ch0 = outdir / "frames" / "vid1" / "ch000"
    ch0.mkdir(parents=True)
    f1 = ch0 / "a.jpg"
    f1.write_bytes(b"\xff\xd8\xff\xd9")

    summary = {
        "chapters": [
            {"index": 0, "title": "A", "start": 0.0, "end": 10.0, "zh": "一", "en": None},
        ],
        "overall": "x",
        "provenance": {"source": "manual", "lang": "zh-TW"},
    }
    meta = {"id": "v1", "title": "t", "duration": 10.0,
            "webpage_url": "u", "uploader": "u"}

    out = render_html(summary, meta, frames=[[f1]], outdir=outdir)
    text = out.read_text(encoding="utf-8")

    assert 'src="frames/vid1/ch000/a.jpg"' in text, "祖先 frames 被吃掉了"
    assert "ancestor" not in text, "相對路徑不該含 outdir 的上層"


def _stub_pipeline(monkeypatch, cli, tmp_path, fps):
    """把 run_pipeline 的前段全部 stub 掉，只留抽幀與 renderer 接線。"""
    ch = {"index": 0, "title": "c", "start": 0.0, "end": 10.0,
          "text": "a", "zh": "s", "en": None}
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "t", "duration": 100.0})
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "pick_source", lambda meta, prefer="auto": {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [ch, dict(ch, index=1)])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([ch, dict(ch, index=1)], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")
    monkeypatch.setattr(cli, "_has_visual_cue", lambda *a, **k: True)
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [2, 1])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [0.0])
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: fps)


def test_run_pipeline_passes_nested_frames_to_renderers(monkeypatch, tmp_path):
    """run_pipeline 要把扁平抽幀結果轉成巢狀再交給 renderer。

    守 M1：把 `cfs = _split_by_chapter(...)` 還原成 `cfs = frames`，
    renderer 會收到扁平 list，這裡就紅。
    """
    import youtube_summary.cli as cli

    fps = [tmp_path / "a.jpg", None, tmp_path / "b.jpg"]
    for f in fps:
        if f is not None:
            f.write_bytes(b"fake")

    _stub_pipeline(monkeypatch, cli, tmp_path, fps)

    got = {}

    def spy_pdf(summary, meta, frames=None, outdir=None):
        got["pdf"] = frames
        d = Path(outdir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "x.pdf"
        p.write_bytes(b"%PDF")
        return p

    def spy_html(summary, meta, frames=None, outdir=None):
        got["html"] = frames
        d = Path(outdir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "x.html"
        p.write_text("<html></html>")
        return p

    monkeypatch.setattr(cli, "render_pdf", spy_pdf)
    monkeypatch.setattr(cli, "render_html", spy_html)

    cli.run_pipeline("https://youtu.be/x",
                     {"format": ["pdf", "html"], "lang": "zh-TW"},
                     tmp_path, tmp_path / "out")

    for key in ("pdf", "html"):
        f = got[key]
        assert isinstance(f, list), f"{key} 應收到 list，實際 {type(f).__name__}"
        assert all(isinstance(g, list) for g in f), f"{key} 應是巢狀 list[list[Path]]，實際 {f}"
        assert f == [[fps[0]], [fps[2]]], f"{key} 章節分組錯：{f}"


def test_run_frames_stage_passes_nested_frames(monkeypatch, tmp_path):
    """_run_frames_stage 也要轉成巢狀。

    守 M2：這個函式獨立於 run_pipeline，改回扁平會 TypeError。
    """
    import youtube_summary.cli as cli

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "x-測試.md").write_text("# x\n", encoding="utf-8")

    fps = [tmp_path / "a.jpg", None]
    for f in fps:
        if f is not None:
            f.write_bytes(b"fake")

    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "t", "duration": 100.0})
    monkeypatch.setattr(cli, "pick_source", lambda meta, prefer="auto": {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [
        {"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}
    ])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([{"index": 0, "title": "c", "start": 0.0, "end": 10.0, "text": "a", "zh": "s", "en": None}], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: out_dir / "x.md")
    monkeypatch.setattr(cli, "_has_visual_cue", lambda *a, **k: True)
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [2])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [0.0])
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: fps)
    monkeypatch.setattr(cli, "should_check_vision", lambda *a, **k: False)

    got = {}

    def spy_html(summary, meta, frames=None, outdir=None):
        got["html"] = frames
        d = Path(outdir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "x.html"
        p.write_text("<html></html>")
        return p

    monkeypatch.setattr(cli, "render_html", spy_html)

    rc = cli._run_frames_stage("https://youtu.be/x", out_dir, "x",
                               {"format": ["html"], "lang": "zh-TW"})

    assert rc == 0, f"_run_frames_stage 應回 0，實際 {rc}"
    assert got.get("html") == [[fps[0]]], f"html 收到錯的 frames：{got.get('html')}"

def test_render_markdown_creates_missing_parent_dirs(tmp_path):
    """out_path 的父目錄不存在時要自動建立。

    守 M8：拿掉 `final_out.parent.mkdir(parents=True, exist_ok=True)`
    這行就 FileNotFoundError。
    """
    from youtube_summary.render_md import render_markdown

    summary = {"chapters": [], "overall": "總結",
               "provenance": {"source": "manual", "lang": "zh-TW"}}
    meta = {"id": "v1", "title": "t", "duration": 10.0,
            "webpage_url": "u", "uploader": "u"}

    # 兩層都不存在
    target = tmp_path / "deep" / "nested" / "out.md"
    assert not target.parent.exists()

    out = render_markdown(summary, meta, outdir=tmp_path, out_path=target)
    assert out.exists(), "父目錄沒被建立，檔案寫不進去"
    assert target.parent.is_dir()


def test_pdf_embeds_one_image_per_chapter(tmp_path):
    """PDF 每章要嵌自己的圖，不是把 list 當字串寫進去。

    守 M4：把 `str(group[0])` 改回 `str(group)`，
    src 會變成 "[PosixPath('...')]"，WeasyPrint 載不到圖。
    """
    from PIL import Image
    from youtube_summary.render_pdf import render_pdf

    ch0 = tmp_path / "frames" / "v1" / "ch000"
    ch1 = tmp_path / "frames" / "v1" / "ch001"
    ch0.mkdir(parents=True)
    ch1.mkdir(parents=True)
    f0 = ch0 / "a.jpg"
    f1 = ch1 / "b.jpg"
    Image.new("RGB", (8, 8), "red").save(f0, "JPEG")
    Image.new("RGB", (8, 8), "blue").save(f1, "JPEG")

    summary = {
        "chapters": [
            {"index": 0, "title": "A", "start": 0, "end": 10, "zh": "a"},
            {"index": 1, "title": "B", "start": 10, "end": 20, "zh": "b"},
        ],
        "overall": "x",
        "provenance": {"source": "manual", "lang": "zh-TW"},
    }
    meta = {"id": "v1", "title": "t", "duration": 20.0,
            "webpage_url": "u", "uploader": "u"}

    out = render_pdf(summary, meta, frames=[[f0], [f1]], outdir=tmp_path)
    raw = out.read_bytes()

    # 1) 不能有 PosixPath 字串（那是把 list 當 str 的症狀）
    assert b"PosixPath" not in raw, "PDF 裡出現 list repr，src 被寫成 [PosixPath(...)]"

    # 2) 用 pdfimages 數真實嵌入了幾張圖（封面 + 2 章 = 3）
    import shutil as _shutil
    import subprocess

    if _shutil.which("pdfimages") is None:
        pytest.skip("pdfimages 不在 PATH（poppler-utils），CI 有裝")

    r = subprocess.run(["pdfimages", "-list", str(out)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, f"pdfimages 失敗：{r.stderr[:200]}"

    # 只算資料列：跳過標題列與 --- 分隔線。
    # 這裡漏掉分隔線就會 off-by-one，少一張圖的突變會存活（2026-11-30 審查指出）。
    rows = []
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        if line.startswith("page"):
            continue
        if set(line.strip()) <= {"-"}:
            continue
        rows.append(line)

    assert len(rows) == 3, (
        f"應 3 張圖（封面 + 2 章），實際 {len(rows)}：\n{r.stdout}"
    )


def test_run_frames_stage_overwrites_existing_md(monkeypatch, tmp_path):
    """_run_frames_stage 要覆寫既有 MD，不是多產一份。

    標題若變了（例如 YouTube 改了），不用 out_path 會產生第二個檔名，
    同一個影片留下兩份 md。
    """
    import youtube_summary.cli as cli

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    old_md = out_dir / "x-舊標題.md"
    old_md.write_text("# 舊\n", encoding="utf-8")

    fps = [tmp_path / "a.jpg"]
    fps[0].write_bytes(b"fake")

    ch = {"index": 0, "title": "c", "start": 0.0, "end": 10.0,
          "text": "a", "zh": "s", "en": None}
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "新標題", "duration": 100.0})
    monkeypatch.setattr(cli, "pick_source", lambda meta, prefer="auto": {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [ch])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([ch], "總結"))
    monkeypatch.setattr(cli, "_has_visual_cue", lambda *a, **k: True)
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [1])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [0.0])
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: fps)
    monkeypatch.setattr(cli, "should_check_vision", lambda *a, **k: False)

    rc = cli._run_frames_stage("https://youtu.be/x", out_dir, "x",
                               {"format": ["md"], "lang": "zh-TW"})

    assert rc == 0
    mds = sorted(p.name for p in out_dir.glob("*.md"))
    assert mds == ["x-舊標題.md"], f"應該只有原本那一份，實際 {mds}"


def test_frame_src_symlinked_frames_under_frames_ancestor(tmp_path):
    """outdir/frames 是 symlink，且祖先目錄也叫 frames。

    resolve 後路徑會跑到 root 外面，單靠 resolve 比對會失敗並退回啟發式，
    於是抓到祖先的 frames。未解析的比對能救回這個案例。
    """
    from youtube_summary.render_common import frame_src

    anc_out = tmp_path / "frames" / "anc" / "out"
    anc_out.mkdir(parents=True)
    real = tmp_path / "realvids" / "vid1"
    real.mkdir(parents=True)
    (anc_out / "frames").symlink_to(tmp_path / "realvids")

    got = frame_src(anc_out / "frames" / "vid1" / "x.jpg", anc_out)
    assert got == "frames/vid1/x.jpg", f"實際 {got}"
    assert "anc" not in got, f"抓到祖先的 frames 了：{got}"


def test_frame_src_symlink_inside_outdir_keeps_video_id(tmp_path):
    """outdir/frames 是指向 outdir 內另一目錄的 symlink，不能吃掉 video_id。

    lexical 比對優先就正確；若先 resolve，會得到 frames/x.jpg（少一層）。
    這是 C6 修法（resolve 優先）引入的邊界 bug，此測試守住。
    """
    from youtube_summary.render_common import frame_src

    out = tmp_path / "out"
    out.mkdir()
    (out / "realframes" / "vid1").mkdir(parents=True)
    (out / "frames").symlink_to(out / "realframes")

    p = out / "frames" / "vid1" / "x.jpg"
    got = frame_src(p, out)
    assert got == "frames/vid1/x.jpg", f"實際 {got}（video_id 層被吃掉）"
