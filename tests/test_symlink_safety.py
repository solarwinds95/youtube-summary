"""安全-1：symlink 穿越防護（工單 .scratch/security/issues/01-symlink-escape.md）。

A1–A7 是工單的探針契約。A8 是額外補的一條：工單規則 1 的「解析後重驗」，
在 A1–A7 裡沒有任何案例非它不可。拿掉它，A1–A7 仍全綠，只有 A8 會紅。

A9–A11 是安全-1 追加的清理探針（main 的 finally 清理，走真的 cli.main）。
U1–U2 是 safe_rmtree_within 自己的邊界（.. 逃逸、root 本身）。

所有外部「受害者」檔案與目錄都建在 tmp_path 底下，這裡絕不碰真實的外部路徑。
"""

from __future__ import annotations

import errno
import os
import time
from pathlib import Path

import pytest

from youtube_summary import cli, local_guard
from youtube_summary.errors import FetchError
from youtube_summary.render_common import slugify
from youtube_summary.render_html import render_html
from youtube_summary.render_md import render_markdown
from youtube_summary.render_pdf import render_pdf

VID = "abcdefghijk"
TITLE = "安全測試影片"
SLUG = slugify(TITLE)


def _summary() -> dict:
    return {
        "chapters": [
            {"index": 0, "title": "第一章", "start": 0.0, "end": 10.0,
             "zh": "甲", "en": None, "text": "甲", "lang": "zh-TW"},
            {"index": 1, "title": "第二章", "start": 10.0, "end": 20.0,
             "zh": "乙", "en": None, "text": "乙", "lang": "zh-TW"},
        ],
        "overall": "總結",
        "provenance": "manual",
    }


def _meta() -> dict:
    return {"id": VID, "title": TITLE, "duration": 20.0,
            "channel": "ch", "url": "https://youtu.be/x", "lang": "zh-Hant"}


def _symlink_case(base: Path, name: str, inside: bool) -> tuple[Path, Path]:
    """建 outdir，在 outdir/<name> 放一個 symlink。目標在 outdir 內或在外部。回 (outdir, 目標)。"""
    outdir = base / "out"
    outdir.mkdir(parents=True)
    target = (outdir / "elsewhere" / name) if inside else (base / "outside" / name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("KEEP", encoding="utf-8")
    (outdir / name).symlink_to(target)
    return outdir, target


def test_a1_failures_jsonl_symlink_is_refused(tmp_path, monkeypatch, capsys):
    """A1：failures.jsonl 是 symlink → 拒絕寫入，外部檔案內容不變。

    R3：record_failure 是記錄、不是閘門。拒絕時改為印到 stderr、不拋例外；
    舊版這裡斷言 raise FetchError，那是 R3 之前的契約，已改掉。
    拒絕本身的安全性不變：外部檔案不得被寫入。
    第二段模擬競態：預檢被繞過（檢查與開檔之間被換成 symlink）時，
    O_NOFOLLOW 仍必須擋住寫入。拿掉 O_NOFOLLOW，第二段必須紅。
    """
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    victim = tmp_path / "outside" / "victim.txt"
    victim.parent.mkdir()
    victim.write_text("victim-original\n", encoding="utf-8")
    (allowed / "failures.jsonl").symlink_to(victim)

    cli.record_failure(allowed, "u", "v", "err", "kind")
    assert "symlink" in capsys.readouterr().err
    assert victim.read_text(encoding="utf-8") == "victim-original\n"

    monkeypatch.setattr(cli, "_safe_write_path", lambda p, root: Path(p))
    cli.record_failure(allowed, "u", "v", "err", "kind")
    assert "無法寫入失敗記錄" in capsys.readouterr().err
    assert victim.read_text(encoding="utf-8") == "victim-original\n"


def test_a2_tmp_symlink_sweep_leaves_external_dir_alone(tmp_path):
    """A2：.tmp 是 symlink → 清理整段跳過，外部目錄不受影響。

    .tmp 指向外部時，is_dir() 會跟隨 symlink，iterdir() 會走進外部，
    超過 24 小時的子目錄就會被 rmtree。拿掉 is_symlink 檢查，這裡必須紅。
    """
    outdir = tmp_path / "allowed"
    outdir.mkdir()
    external = tmp_path / "outside_tmp"
    old_job = external / "old_job"
    old_job.mkdir(parents=True)
    precious = old_job / "data.bin"
    precious.write_text("precious", encoding="utf-8")
    ancient = time.time() - 48 * 3600
    os.utime(old_job, (ancient, ancient))
    (outdir / ".tmp").symlink_to(external, target_is_directory=True)

    assert cli._sweep_stale_tmp(outdir) == 0
    assert old_job.is_dir(), "外部目錄被 sweep 刪掉了"
    assert precious.read_text(encoding="utf-8") == "precious"


def test_a3_pdf_symlink_is_refused(tmp_path):
    """A3：outdir/<vid>-<slug>.pdf 是 symlink → render_pdf 拒絕，目標內容不變。

    目標分兩種：在 outdir 內（只有 symlink 檢查擋得住，因為解析後仍在 outdir 內），
    以及在外部（實際攻擊情境）。兩種都必須拒絕。
    """
    name = f"{VID}-{SLUG}.pdf"
    for inside in (True, False):
        outdir, target = _symlink_case(tmp_path / f"a3-{inside}", name, inside)
        with pytest.raises(FetchError) as info:
            render_pdf(_summary(), _meta(), outdir=outdir)
        assert info.value.kind == "symlink_escape"
        assert target.read_text(encoding="utf-8") == "KEEP"


def test_a4_md_and_html_symlink_is_refused(tmp_path):
    """A4：outdir/xxx.md 與 outdir/xxx.html 是 symlink → 拒絕，目標內容不變。"""
    for inside in (True, False):
        outdir, target = _symlink_case(tmp_path / f"a4-md-{inside}",
                                       f"{VID}-{SLUG}.md", inside)
        with pytest.raises(FetchError) as info:
            render_markdown(_summary(), _meta(), outdir=outdir)
        assert info.value.kind == "symlink_escape"
        assert target.read_text(encoding="utf-8") == "KEEP"

        outdir, target = _symlink_case(tmp_path / f"a4-html-{inside}",
                                       f"{VID}.html", inside)
        with pytest.raises(FetchError) as info:
            render_html(_summary(), _meta(), outdir=outdir)
        assert info.value.kind == "symlink_escape"
        assert target.read_text(encoding="utf-8") == "KEEP"


def test_a5_symlinked_outdir_is_rejected(tmp_path, monkeypatch):
    """A5（已反轉，2026-12-01）：outdir 本身是 symlink → 拒絕。

    原本這條斷言「解析後在白名單內就允許」。SEC-05 撤銷了那個例外
    （使用者要求「不許用 symlink」，不是「遇到時拒絕」），
    所以 realpath 落在白名單內也不再接受。
    """
    allowed = tmp_path / "allowed_root"
    real_out = allowed / "real_out"
    real_out.mkdir(parents=True)
    link = allowed / "link_out"
    link.symlink_to(real_out, target_is_directory=True)
    monkeypatch.setattr(local_guard, "ALLOWED_OUTPUT_DIRS", (str(allowed),))

    config = {"providers": [{"baseUrl": "http://127.0.0.1:1234/v1"}],
              "model": {"fallbacks": []}}
    violations = local_guard.check_local_only(config, str(link))
    assert violations, "symlink 的 outdir 應被拒絕"
    # 真目錄仍可用（正對照，防修過頭）
    assert local_guard.check_local_only(config, str(real_out)) == []
    render_markdown(_summary(), _meta(), outdir=real_out)
    written = real_out / f"{VID}-{SLUG}.md"
    assert written.exists(), "真目錄應該寫得進去"
    assert "甲" in written.read_text(encoding="utf-8")


def test_a6_normal_paths_write_successfully(tmp_path):
    """A6（正對照）：一般路徑寫入成功：md、html、pdf、failures.jsonl。"""
    outdir = tmp_path / "normal"
    md = render_markdown(_summary(), _meta(), outdir=outdir)
    assert md == outdir / f"{VID}-{SLUG}.md"
    assert "甲" in md.read_text(encoding="utf-8")

    html = render_html(_summary(), _meta(), outdir=outdir)
    assert html == outdir / f"{VID}.html"
    assert "甲" in html.read_text(encoding="utf-8")

    pdf = render_pdf(_summary(), _meta(), outdir=outdir)
    assert pdf.is_absolute()
    assert pdf.stat().st_size > 0

    cli.record_failure(outdir, "u", "v", "err", "kind")
    lines = (outdir / "failures.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_a7_real_subdirectory_write_succeeds(tmp_path):
    """A7（正對照）：子目錄是真的目錄 → 寫入成功；不存在的子目錄也照建。"""
    outdir = tmp_path / "a7" / "out"
    real_sub = outdir / "real_sub"
    real_sub.mkdir(parents=True)
    target = real_sub / "x.md"
    assert render_markdown(_summary(), _meta(), outdir=outdir, out_path=target) == target
    assert "甲" in target.read_text(encoding="utf-8")

    deeper = outdir / "new" / "deeper" / "y.md"
    render_markdown(_summary(), _meta(), outdir=outdir, out_path=deeper)
    assert deeper.exists()


def test_a8_parent_dir_symlink_escaping_outdir_is_refused(tmp_path):
    """A8（額外，工單規則 1 的解析後重驗）：outdir/sub 是指向外部的目錄 symlink。

    寫 outdir/sub/x.md 時，目標本身不是 symlink，is_symlink() 擋不住，
    只有「解析後仍在 outdir 內」能擋下。拿掉那段檢查，這裡必須紅。
    """
    outdir = tmp_path / "a8" / "out"
    outdir.mkdir(parents=True)
    outside = tmp_path / "a8" / "outside"
    outside.mkdir()
    (outdir / "sub").symlink_to(outside, target_is_directory=True)

    with pytest.raises(FetchError) as info:
        render_markdown(_summary(), _meta(), outdir=outdir,
                        out_path=outdir / "sub" / "x.md")
    assert info.value.kind == "symlink_escape"
    assert list(outside.iterdir()) == [], "寫到了 outdir 外部"




def test_t1_md_target_symlink_after_check_eloop(tmp_path, monkeypatch):
    """T1: md 目標在檢查後被換成 symlink -> ELOOP, 外部檔不變。"""
    outdir = tmp_path / "out"
    outdir.mkdir()
    md_path = outdir / f"{VID}-{SLUG}.md"
    victim = tmp_path / "outside" / "victim.txt"
    victim.parent.mkdir()
    victim.write_text("victim-original\n", encoding="utf-8")

    # 先建一般檔讓預檢通過, 再換成 symlink (模擬 TOCTOU: 檢查後被換)
    md_path.write_text("original\n", encoding="utf-8")
    md_path.unlink()
    md_path.symlink_to(victim)

    monkeypatch.setattr(
        "youtube_summary.render_md._safe_write_path", lambda p, root: Path(p)
    )

    with pytest.raises(OSError) as info:
        render_markdown(_summary(), _meta(), outdir=outdir, out_path=md_path)
    assert info.value.errno == errno.ELOOP
    assert victim.read_text(encoding="utf-8") == "victim-original\n"


def test_t2_html_target_symlink_after_check_eloop(tmp_path, monkeypatch):
    """T2: html 目標在檢查後被換成 symlink -> ELOOP, 外部檔不變。"""
    outdir = tmp_path / "out"
    outdir.mkdir()
    victim = tmp_path / "outside" / "victim.txt"
    victim.parent.mkdir()
    victim.write_text("victim-original\n", encoding="utf-8")

    html_path = outdir / f"{VID}.html"
    html_path.write_text("original\n", encoding="utf-8")
    html_path.unlink()
    html_path.symlink_to(victim)

    monkeypatch.setattr(
        "youtube_summary.render_html._safe_write_path", lambda p, root: Path(p)
    )

    with pytest.raises(OSError) as info:
        render_html(_summary(), _meta(), outdir=outdir)
    assert info.value.errno == errno.ELOOP
    assert victim.read_text(encoding="utf-8") == "victim-original\n"


def test_t3_pdf_target_symlink_replaced_not_written(tmp_path, monkeypatch):
    """T3: pdf 目標在檢查後被換成 symlink -> os.replace 換掉連結本身, 外部檔不變。"""
    outdir = tmp_path / "out"
    outdir.mkdir()
    pdf_path = outdir / f"{VID}-{SLUG}.pdf"
    victim = tmp_path / "outside" / "victim.txt"
    victim.parent.mkdir()
    victim.write_text("victim-original\n", encoding="utf-8")

    pdf_path.write_text("original\n", encoding="utf-8")
    pdf_path.unlink()
    pdf_path.symlink_to(victim)

    monkeypatch.setattr(
        "youtube_summary.render_pdf._safe_write_path", lambda p, root: Path(p)
    )

    render_pdf(_summary(), _meta(), outdir=outdir)

    assert not pdf_path.is_symlink()
    assert victim.read_text(encoding="utf-8") == "victim-original\n"


def test_t4_md_parent_dir_symlink_refused(tmp_path):
    """T4: md 的 parent 是 symlink -> _safe_mkdir 拒絕, 即使解析後仍在 outdir 內。"""
    outdir = tmp_path / "out"
    real_sub = outdir / "real_sub"
    real_sub.mkdir(parents=True)
    (outdir / "sub").symlink_to(real_sub, target_is_directory=True)

    md_path = outdir / "sub" / "x.md"

    with pytest.raises(FetchError) as info:
        render_markdown(_summary(), _meta(), outdir=outdir, out_path=md_path)
    assert info.value.kind == "symlink_escape"


def test_t5_normal_write_succeeds(tmp_path):
    """T5: 正常情況 md/html/pdf 都寫入成功, 內容正確。"""
    outdir = tmp_path / "out"

    md = render_markdown(_summary(), _meta(), outdir=outdir)
    assert "甲" in md.read_text(encoding="utf-8")

    html = render_html(_summary(), _meta(), outdir=outdir)
    assert "甲" in html.read_text(encoding="utf-8")

    pdf = render_pdf(_summary(), _meta(), outdir=outdir)
    assert pdf.stat().st_size > 0


# ── 安全-1 追加：main() 的 finally 清理（走真的 cli.main）──────────────


def _run_main(outdir: Path, monkeypatch, allowed_root: Path) -> int:
    """跑真的 cli.main：白名單是真的 enforce_local_only，清理路徑也是真的。

    只替換兩處：磁碟空間檢查（環境相依）與 run_pipeline 本體（網路）。
    run_pipeline 的替身只做 pipeline 會做的兩件事：建暫存目錄、寫 md。
    """
    monkeypatch.setattr(local_guard, "ALLOWED_OUTPUT_DIRS", (str(allowed_root),))
    monkeypatch.setattr(cli, "_check_disk_space", lambda *a, **k: None)
    # main() 要先拿標題才能組「日期/標題」資料夾；這幾條測的是清理與入口掃描，
    # 不測 yt-dlp，所以替身化。
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": VID, "title": "symlink-safety"})

    def fake_run(url, opts, tmp_dir, out_dir, *, need_visual, wanted):
        Path(tmp_dir).mkdir(parents=True, exist_ok=True)
        md = render_markdown(_summary(), _meta(), outdir=Path(out_dir))
        return {"md": md, "pdf": None, "html": None}

    monkeypatch.setattr(cli, "run_pipeline", fake_run)
    return cli.main([f"https://www.youtube.com/watch?v={VID}", "-o", str(outdir)])


def test_a9_main_cleanup_through_symlinked_tmp_spares_targets(tmp_path, monkeypatch):
    """A9（清理）：outdir/.tmp 是 symlink，main() 的 finally 清理不得刪 symlink 目標內的 <vid>/。

    目標分兩種：外部（攻擊情境），以及 outdir 內（只有 symlink 檢查擋得住，
    因為解析後仍在 outdir 內）。拿掉 safe_rmtree_within 的 symlink 檢查，in-root 那種必須紅。
    """
    for label, inside in (("external", False), ("inroot", True)):
        base = tmp_path / f"a9-{label}"
        allowed = base / "allowed"
        allowed.mkdir(parents=True)
        target_root = (allowed / "realtmp") if inside else (base / "outside")
        keep = target_root / VID / "keep.bin"
        keep.parent.mkdir(parents=True)
        keep.write_text("precious", encoding="utf-8")
        (allowed / ".tmp").symlink_to(target_root, target_is_directory=True)

        # 安全-5：入口掃描在任何寫入之前就中止，不會走到清理。
        with pytest.raises(SystemExit) as exc:
            _run_main(allowed, monkeypatch, base)
        assert "symlink" in str(exc.value), f"[{label}] 應說明是 symlink 造成"
        assert keep.read_text(encoding="utf-8") == "precious", (
            f"[{label}] 資料被動到了"
        )


def test_a10_main_cleanup_when_tmp_vid_dir_is_symlink(tmp_path, monkeypatch):
    """A10（清理）：outdir/.tmp/<vid> 本身是指向外部的 symlink，清理不得碰外部目錄。

    shutil.rmtree 對頂層 symlink 本來就拒絕，所以修前也是綠的；
    這條是回歸守門：日後若換掉 rmtree 的刪除方式，這裡會紅。
    """
    base = tmp_path / "a10"
    allowed = base / "allowed"
    (allowed / ".tmp").mkdir(parents=True)
    external = base / "outside" / VID
    external.mkdir(parents=True)
    keep = external / "keep.bin"
    keep.write_text("precious", encoding="utf-8")
    (allowed / ".tmp" / VID).symlink_to(external, target_is_directory=True)

    # 安全-5：入口掃描先中止，外部資料不受影響。
    with pytest.raises(SystemExit):
        _run_main(allowed, monkeypatch, base)
    assert keep.read_text(encoding="utf-8") == "precious"


def test_a11_normal_cleanup_still_removes_tmp(tmp_path, monkeypatch):
    """A11（正對照）：.tmp 是真目錄 → 清理照常刪 .tmp/<vid>。

    outdir 本身是合法 symlink（解析後在白名單內，工單 A5）時也照刪。
    """
    base = tmp_path / "a11a"
    allowed = base / "allowed"
    (allowed / ".tmp" / VID).mkdir(parents=True)
    (allowed / ".tmp" / VID / "leftover.bin").write_text("x", encoding="utf-8")
    assert _run_main(allowed, monkeypatch, base) == 0
    assert not (allowed / ".tmp" / VID).exists(), "正常情況下 .tmp/<vid> 應被清掉"

    # 安全-5：outdir 本身是 symlink 一律拒絕（A5 例外已撤銷）。
    base = tmp_path / "a11b"
    real = base / "allowed" / "real_out"
    (real / ".tmp" / VID).mkdir(parents=True)
    (real / ".tmp" / VID / "leftover.bin").write_text("x", encoding="utf-8")
    link = base / "allowed" / "link_out"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(SystemExit) as exc:
        _run_main(link, monkeypatch, base)
    # 拒絕訊息可能來自兩道防線（islink 檢查或 realpath 白名單），
    # 兩者都是「拒絕」，不必限定字詞。
    msg = str(exc.value)
    assert "not in allowed output dirs" in msg or "symlink" in msg, (
        f"應說明拒絕原因，得: {msg}"
    )
    assert (real / ".tmp" / VID).exists(), "被拒絕時不該動到目標"


def test_u1_dotdot_escape_is_refused(tmp_path):
    """U1（safe_rmtree_within 單元）：路徑含 .. 逃到 root 之外 → 拒絕，外部目錄不受影響。

    root/a 必須真的存在：否則作業系統解析失敗，rmtree 什麼也不做，測試會假綠。
    拿掉解析後的 root 包含檢查，這裡必須紅。
    """
    from youtube_summary.local_guard import safe_rmtree_within

    root = tmp_path / "allowed"
    (root / "a").mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.mkdir()
    keep = victim / "keep.bin"
    keep.write_text("precious", encoding="utf-8")
    escape = root / "a" / ".." / ".." / "victim"

    assert safe_rmtree_within(escape, root) == 0
    assert keep.read_text(encoding="utf-8") == "precious"


def test_u2_root_itself_is_refused(tmp_path):
    """U2（safe_rmtree_within 單元）：path 等於 root 本身 → 拒絕，不得刪掉整個 outdir。

    拿掉 path == root 的守門，這裡必須紅。
    """
    from youtube_summary.local_guard import safe_rmtree_within

    root = tmp_path / "allowed"
    root.mkdir()
    keep = root / "keep.bin"
    keep.write_text("precious", encoding="utf-8")

    assert safe_rmtree_within(root, root) == 0
    assert keep.read_text(encoding="utf-8") == "precious"
