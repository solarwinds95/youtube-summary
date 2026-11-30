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


def _stub_pipeline(monkeypatch, cli, tmp_path):
    """把 run_pipeline 的前段（網路、轉錄、摘要）換成假資料。

    抽幀由各測試自行 stub（_extract_and_describe），這裡不碰抽幀相關函式。
    """
    ch0 = {"index": 0, "title": "c0", "start": 0.0, "end": 10.0,
           "text": "a", "zh": "s", "en": None}
    ch1 = dict(ch0, index=1, title="c1", start=10.0, end=20.0)
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "t", "duration": 100.0})
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "pick_source", lambda meta, prefer="auto": {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 20.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [ch0, ch1])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([ch0, ch1], "總結"))
    monkeypatch.setattr(cli, "render_markdown", lambda *a, **k: tmp_path / "x.md")


def test_run_pipeline_passes_nested_frames_to_renderers(monkeypatch, tmp_path):
    """run_pipeline 把 _extract_and_describe 回的巢狀結果原樣交給 renderer。

    守：run_pipeline 不得把巢狀攤平成扁平 list 再交出去。
    變異例：`frames=[p for g in chapter_frames for p in g]`，
    renderer 會收到 [a0, a1, b0]，這裡紅。
    """
    import youtube_summary.cli as cli

    a0, a1, b0 = tmp_path / "a0.jpg", tmp_path / "a1.jpg", tmp_path / "b0.jpg"
    nested = [[a0, a1], [b0]]
    descs = [["甲一", "甲二"], ["乙一"]]
    _stub_pipeline(monkeypatch, cli, tmp_path)
    monkeypatch.setattr(cli, "_extract_and_describe", lambda *a, **k: (nested, descs))

    got: dict = {}

    def spy_pdf(summary, meta, frames=None, outdir=None, chapter_descriptions=None):
        got["pdf"] = (frames, chapter_descriptions)
        d = Path(outdir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "x.pdf"
        p.write_bytes(b"%PDF")
        return p

    def spy_html(summary, meta, frames=None, outdir=None, chapter_descriptions=None):
        got["html"] = (frames, chapter_descriptions)
        d = Path(outdir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "x.html"
        p.write_text("<html></html>")
        return p

    monkeypatch.setattr(cli, "render_pdf", spy_pdf)
    monkeypatch.setattr(cli, "render_html", spy_html)

    cli.run_pipeline("https://youtu.be/x",
                     {"format": ["pdf", "html"], "lang": "zh-TW"},
                     tmp_path, tmp_path / "out",
                     need_visual=True, wanted=["pdf", "html"])

    for key in ("pdf", "html"):
        frames, descriptions = got[key]
        assert frames == nested, f"{key} 收到的 frames 不是原樣的巢狀結構：{frames}"
        assert descriptions == descs, f"{key} 收到的描述錯：{descriptions}"


def test_finish_passes_nested_frames_to_renderers(monkeypatch, tmp_path):
    """finish_pipeline 與 run_pipeline 共用 _extract_and_describe，分章後巢狀交給 html。

    這裡不 stub 分章：allocate → extract → None 過濾都走真的程式碼，
    只換掉 I/O（影片下載、ffmpeg）與前段網路呼叫。
    守：finish 若改成扁平 frames 或漏掉 None 過濾，html 收到的結構就不對，這裡紅。
    """
    import youtube_summary.cli as cli

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    md = out_dir / "x-測試.md"
    md.write_text("# x\n", encoding="utf-8")

    frame_a = tmp_path / "a.jpg"
    ch = {"index": 0, "title": "c", "start": 0.0, "end": 10.0,
          "text": "a", "zh": "s", "en": None}
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "t", "duration": 100.0})
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "pick_source", lambda meta, prefer="auto": {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [ch])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([ch], "總結"))
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [2])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [0.0, 1.0])
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *args, **kw: [frame_a, None])

    got: dict = {}

    def spy_html(summary, meta, frames=None, outdir=None, chapter_descriptions=None):
        got["html"] = frames
        d = Path(outdir)
        d.mkdir(parents=True, exist_ok=True)
        p = d / "x.html"
        p.write_text("<html></html>")
        return p

    monkeypatch.setattr(cli, "render_html", spy_html)

    res = cli.finish_pipeline("https://youtu.be/x",
                              {"lang": "zh-TW", "no_describe": True},
                              out_dir, "x", md, ["html"])

    assert got.get("html") == [[frame_a]], f"html 應收到巢狀且已濾掉 None 的 frames：{got.get('html')}"
    assert res["html"] is not None, "wanted 含 html，應有產出"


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


def test_finish_rewrites_same_md(monkeypatch, tmp_path):
    """finish_pipeline 覆寫既有 md（out_path=md_path），不是多產一份。

    標題變了（新標題 ≠ 舊檔名的 slug）時，不指定 out_path 會寫出 x-新標題.md，
    舊的 x-舊標題.md 留著，同一支影片兩份 md。
    守 M2：拿掉 finish_pipeline 裡 render_markdown 的 out_path=md_path，這裡紅。
    必須走到 render_markdown（描述非 None），否則 M2 所在的那一行不會被執行。
    """
    import youtube_summary.cli as cli

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    old_md = out_dir / "x-舊標題.md"
    old_md.write_text("# 舊\n", encoding="utf-8")

    ch = {"index": 0, "title": "c", "start": 0.0, "end": 10.0,
          "text": "a", "zh": "s", "en": None}
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": "x", "title": "新標題", "duration": 100.0})
    monkeypatch.setattr(cli, "check_duration", lambda *a, **k: None)
    monkeypatch.setattr(cli, "pick_source", lambda meta, prefer="auto": {"kind": "manual", "lang": "zh-TW"})
    monkeypatch.setattr(cli, "acquire_transcript", lambda *a, **k: ([{"start": 0.0, "end": 10.0, "text": "a"}], "manual"))
    monkeypatch.setattr(cli, "split_chapters", lambda *a, **k: [ch])
    monkeypatch.setattr(cli, "summarize_all", lambda *a, **k: ([ch], "總結"))
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [1])
    monkeypatch.setattr(cli, "pick_timestamps", lambda *a, **k: [0.0])
    monkeypatch.setattr(cli, "fetch_video", lambda *a, **k: tmp_path / "v.mp4")
    monkeypatch.setattr(cli, "extract_frames", lambda *a, **k: [tmp_path / "a.jpg"])
    monkeypatch.setattr(cli, "describe_chapter_frames", lambda cf, **k: ["畫面描述甲"])

    cli.finish_pipeline("https://youtu.be/x", {"lang": "zh-TW", "no_describe": False},
                        out_dir, "x", old_md, [])

    mds = sorted(p.name for p in out_dir.glob("*.md"))
    assert mds == ["x-舊標題.md"], f"應只有原本那一份，實際 {mds}"
    text = old_md.read_text(encoding="utf-8")
    assert "畫面描述甲" in text, "既有 md 應被覆寫，且含畫面描述"
    assert "新標題" in text, "覆寫後的標題應是新的"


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


# ── _extract_and_describe：逐章分組、None 不跨章位移、描述對齊 ──────

def test_extract_and_describe_groups_frames_per_chapter(monkeypatch, tmp_path):
    """allocate 回 [2, 0, 1]：章 0 得 2 張、章 1 得 0 張、章 2 得 1 張。

    守：每章各自的子目錄 chNNN（不同章的圖不會因秒數相同而互相覆蓋）；
    n=0 的章不呼叫 extract_frames，所以只呼叫兩次，目錄是 ch000 與 ch002。
    """
    import youtube_summary.cli as cli

    chapters = [
        {"index": 0, "title": "A", "start": 0.0, "end": 10.0, "text": "a"},
        {"index": 1, "title": "B", "start": 10.0, "end": 20.0, "text": "b"},
        {"index": 2, "title": "C", "start": 20.0, "end": 30.0, "text": "c"},
    ]
    calls: list[str] = []

    def fake_extract(video, ts, outdir, **k):
        calls.append(Path(outdir).name)
        return [Path(outdir) / f"f{j}.jpg" for j in range(len(ts))]

    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [2, 0, 1])
    monkeypatch.setattr(cli, "pick_timestamps", lambda ch, text, count=None: [0.0] * (count or 0))
    monkeypatch.setattr(cli, "extract_frames", fake_extract)

    cf, cd = cli._extract_and_describe(
        "https://youtu.be/x", {"no_describe": True}, chapters,
        {"id": "v", "duration": 30.0}, tmp_path, video_path=tmp_path / "v.mp4")

    base = tmp_path / "frames" / "v"
    assert calls == ["ch000", "ch002"], f"抽幀目錄或呼叫次數不對：{calls}"
    assert cf == [
        [base / "ch000" / "f0.jpg", base / "ch000" / "f1.jpg"],
        [],
        [base / "ch002" / "f0.jpg"],
    ], f"分組錯：{cf}"
    assert cd is None, "no_describe 時描述為 None"


def test_extract_and_describe_none_does_not_shift_across_chapters(monkeypatch, tmp_path):
    """章 0 抽回 [a0, None]：只剩 a0；章 1 的 b0 必須留在章 1。

    守：None 的過濾要在分章「之後」做。若先把扁平結果濾掉 None 再按 counts 切，
    章 0 會拿到 [a0, b0]，章 1 變空。
    """
    import youtube_summary.cli as cli

    a0, b0 = tmp_path / "a0.jpg", tmp_path / "b0.jpg"
    chapters = [
        {"index": 0, "title": "A", "start": 0.0, "end": 10.0, "text": "a"},
        {"index": 1, "title": "B", "start": 10.0, "end": 20.0, "text": "b"},
    ]
    by_dir = {"ch000": [a0, None], "ch001": [b0]}
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [2, 1])
    monkeypatch.setattr(cli, "pick_timestamps", lambda ch, text, count=None: [0.0] * (count or 0))
    monkeypatch.setattr(cli, "extract_frames",
                        lambda video, ts, outdir, **k: by_dir[Path(outdir).name])

    cf, _ = cli._extract_and_describe(
        "https://youtu.be/x", {"no_describe": True}, chapters,
        {"id": "v", "duration": 20.0}, tmp_path, video_path=tmp_path / "v.mp4")

    assert cf == [[a0], [b0]], f"None 讓章節位移：{cf}"


def test_extract_and_describe_descriptions_align_with_chapters(monkeypatch, tmp_path):
    """描述與章節一一對齊：沒有圖的章得到 []，不是 None，也不會拿到別章的描述。"""
    import youtube_summary.cli as cli

    a0, c0 = tmp_path / "a0.jpg", tmp_path / "c0.jpg"
    chapters = [
        {"index": 0, "title": "A", "start": 0.0, "end": 10.0, "text": "a"},
        {"index": 1, "title": "B", "start": 10.0, "end": 20.0, "text": "b"},
        {"index": 2, "title": "C", "start": 20.0, "end": 30.0, "text": "c"},
    ]
    by_dir = {"ch000": [a0], "ch002": [c0]}
    monkeypatch.setattr(cli, "allocate_frames", lambda *a, **k: [1, 0, 1])
    monkeypatch.setattr(cli, "pick_timestamps", lambda ch, text, count=None: [0.0] * (count or 0))
    monkeypatch.setattr(cli, "extract_frames",
                        lambda video, ts, outdir, **k: by_dir[Path(outdir).name])
    monkeypatch.setattr(cli, "describe_chapter_frames",
                        lambda cf, **k: [f"畫面{p.stem}" for p in cf])

    cf, cd = cli._extract_and_describe(
        "https://youtu.be/x", {}, chapters,
        {"id": "v", "duration": 30.0}, tmp_path, video_path=tmp_path / "v.mp4")

    assert cf == [[a0], [], [c0]], f"分組錯：{cf}"
    assert cd == [["畫面a0"], [], ["畫面c0"]], f"描述沒有與章節對齊：{cd}"
