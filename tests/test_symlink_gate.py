"""安全-5：啟動時掃描 symlink／硬連結。

守的突變：
  G1  輸出樹內有 symlink → 啟動即中止（不能等到寫入時才擋）
  G2  輸出目錄本身是 symlink → 中止（A5 例外已撤銷）
  G3  硬連結 → 中止（is_symlink() 看不到，但一樣能把寫入導到外部）
  G4  正常樹 → 放行（正對照，防止修過頭）
  G5  backup/ 底下的 symlink → 放行（備份工具會建立，不是攻擊）

為什麼需要入口掃描而不是逐點檢查：逐點檢查只在「寫入那一刻」看那條路徑，
而 ffmpeg/yt-dlp 是子程序，根本不經過 Python 的檢查。
"""
import os

import pytest

from youtube_summary.local_guard import reject_symlinks_in_tree


def test_clean_tree_passes(tmp_path):
    """正對照：乾淨的樹不會被擋。守 G4。"""
    (tmp_path / "out" / "sub").mkdir(parents=True)
    (tmp_path / "out" / "a.md").write_text("x", encoding="utf-8")
    (tmp_path / "out" / "sub" / "b.pdf").write_text("y", encoding="utf-8")
    reject_symlinks_in_tree(tmp_path / "out")  # 不拋錯


def test_symlink_in_tree_is_refused(tmp_path):
    """樹內任一層有 symlink → 中止。守 G1。"""
    out = tmp_path / "out"
    out.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (out / "link").symlink_to(outside)

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(out)
    assert "symlink" in str(exc.value)
    assert "link" in str(exc.value), "訊息要指出是哪個路徑"


def test_nested_symlink_is_refused(tmp_path):
    """深層的 symlink 也要抓到。"""
    out = tmp_path / "out"
    (out / "a" / "b").mkdir(parents=True)
    (out / "a" / "b" / "link").symlink_to(tmp_path)

    with pytest.raises(SystemExit):
        reject_symlinks_in_tree(out)


def test_root_itself_symlink_is_refused(tmp_path):
    """輸出目錄本身是 symlink → 中止。守 G2（A5 例外已撤銷）。"""
    real = tmp_path / "real_out"
    real.mkdir()
    link = tmp_path / "link_out"
    link.symlink_to(real, target_is_directory=True)

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(link)
    assert "本身" in str(exc.value)


def test_hard_link_is_refused(tmp_path):
    """一般檔案的硬連結 → 中止。守 G3。"""
    out = tmp_path / "out"
    out.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("victim", encoding="utf-8")
    os.link(outside, out / "hardlink.md")

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(out)
    assert "硬連結" in str(exc.value)


def test_directory_hard_link_count_is_fine(tmp_path):
    """目錄的 st_nlink > 1 是正常的（每個子目錄 +1），不能誤擋。"""
    out = tmp_path / "out"
    (out / "a" / "b" / "c").mkdir(parents=True)
    reject_symlinks_in_tree(out)  # 不拋錯


def test_backup_subdir_is_skipped(tmp_path):
    """backup/ 底下的 symlink 放行（備份工具會建立）。守 G5。"""
    out = tmp_path / "out"
    (out / "backup").mkdir(parents=True)
    real = out / "backup" / "2026-11-30"
    real.mkdir()
    (out / "backup" / "latest").symlink_to(real, target_is_directory=True)

    reject_symlinks_in_tree(out)  # 不拋錯


def test_symlink_outside_backup_still_refused(tmp_path):
    """但 backup/ 以外的 symlink 仍要擋（不能因為有排除就全放）。"""
    out = tmp_path / "out"
    (out / "backup").mkdir(parents=True)
    (out / "frames").mkdir()
    (out / "frames" / "evil").symlink_to(tmp_path)

    with pytest.raises(SystemExit):
        reject_symlinks_in_tree(out)


def test_missing_dir_is_fine(tmp_path):
    """目錄不存在時不拋錯（後續流程會建立它）。"""
    reject_symlinks_in_tree(tmp_path / "nonexistent")


def test_frames_dir_is_symlink_refused(tmp_path):
    """S1: frames/<vid>/ 是 symlink → 啟動中止。"""
    out = tmp_path / "out"
    (out / "frames").mkdir(parents=True)
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (out / "frames" / "vid1").symlink_to(outside, target_is_directory=True)

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(out)
    assert "symlink" in str(exc.value)


def test_chapter_dir_is_symlink_refused(tmp_path):
    """S2: frames/<vid>/chNNN/ 是 symlink → 啟動中止。"""
    out = tmp_path / "out"
    (out / "frames" / "vid1").mkdir(parents=True)
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (out / "frames" / "vid1" / "ch001").symlink_to(outside, target_is_directory=True)

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(out)
    assert "symlink" in str(exc.value)


def test_tmp_dir_is_symlink_refused(tmp_path):
    """S3: .tmp/<vid>/ 是 symlink → 啟動中止。"""
    out = tmp_path / "out"
    (out / ".tmp").mkdir(parents=True)
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (out / ".tmp" / "vid1").symlink_to(outside, target_is_directory=True)

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(out)
    assert "symlink" in str(exc.value)


def test_file_layer_symlink_is_refused(tmp_path):
    """S4: frames/<vid>/frame_1.0.jpg 是檔案層 symlink → 啟動中止。"""
    out = tmp_path / "out"
    (out / "frames" / "vid1").mkdir(parents=True)
    external_file = tmp_path / "outside.txt"
    external_file.write_text("victim", encoding="utf-8")
    (out / "frames" / "vid1" / "frame_1.0.jpg").symlink_to(external_file)

    with pytest.raises(SystemExit) as exc:
        reject_symlinks_in_tree(out)
    assert "symlink" in str(exc.value)


def test_clean_frames_and_tmp_pass(tmp_path):
    """S5: 以上全部正常 → 放行（正對照）。"""
    out = tmp_path / "out"
    (out / "frames" / "vid1").mkdir(parents=True)
    (out / ".tmp" / "vid1").mkdir(parents=True)
    (out / "frames" / "vid1" / "frame_1.0.jpg").write_text("x", encoding="utf-8")
    (out / ".tmp" / "vid1" / "chunk.txt").write_text("y", encoding="utf-8")

    reject_symlinks_in_tree(out)  # 不拋錯
