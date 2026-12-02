"""安全-4：目錄建立不得經由 symlink。

守的突變：
  M4  frame 輸出目錄正常 → 必須能寫（正對照，防止修過頭）
  A5  outdir 本身是 symlink（合法用法）→ 必須能寫

為什麼要這組測試：`mkdir(parents=True)` 會跟隨 symlink。實測在
`link -> outside` 時呼叫 `link/ch000` 的 mkdir，會在 outside 底下建立目錄，
之後抽出的每一張圖都寫進外部。`_safe_write_path` 只看最後一個路徑元件，
看不到父層的 symlink，所以這條路徑過去完全沒有防護。

2026-12-02：原本整檔被「移除抽幀」的子代理刪掉。檔內 8 條裡有 6 條
守的是 `_safe_mkdir`（仍在 local_guard.py:258 使用，fetch.py 與
render_md.py 都叫它），只有 2 條測 extract_frames。這裡保留 _safe_mkdir
的 6 條，抽幀的 2 條不再需要。
"""

import pytest

from youtube_summary.errors import FetchError
from youtube_summary.local_guard import _safe_mkdir


def test_safe_mkdir_normal_path(tmp_path):
    """正對照：正常路徑可以建立。守 M4。"""
    target = tmp_path / "out" / "a" / "b"
    got = _safe_mkdir(target, root=tmp_path / "out")
    assert got == target
    assert target.is_dir()


def test_safe_mkdir_target_is_root(tmp_path):
    """target == root 時直接建立（root 是 symlink 也合法，A5）。"""
    root = tmp_path / "out"
    root.mkdir()
    got = _safe_mkdir(root, root=root)
    assert got == root
    assert root.is_dir()


def test_safe_mkdir_rejects_symlink_component(tmp_path):
    """路徑中間有一層是 symlink → 拒絕。守 M1/M2。"""
    outside = tmp_path / "outside"
    outside.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    link = out / "sub"
    link.symlink_to(outside)

    with pytest.raises(FetchError, match="symlink"):
        _safe_mkdir(link / "deep" / "dir", root=out)

    assert list(outside.iterdir()) == [], "外部目錄不該被建立任何東西"


def test_safe_mkdir_rejects_target_symlink(tmp_path):
    """目標本身就是 symlink → 拒絕。"""
    outside = tmp_path / "outside"
    outside.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    link = out / "target"
    link.symlink_to(outside)

    with pytest.raises(FetchError, match="symlink"):
        _safe_mkdir(link, root=out)


def test_safe_mkdir_rejects_outside_root(tmp_path):
    """路徑不在 root 之下 → 拒絕。"""
    (tmp_path / "out").mkdir()
    (tmp_path / "other").mkdir()
    with pytest.raises(FetchError, match="不在"):
        _safe_mkdir(tmp_path / "other" / "x", root=tmp_path / "out")


def test_safe_mkdir_allows_symlinked_root(tmp_path):
    """root 本身是 symlink，但目標在它之下 → 允許（A5）。"""
    real_out = tmp_path / "real_out"
    real_out.mkdir()
    out_link = tmp_path / "out_link"
    out_link.symlink_to(real_out)

    got = _safe_mkdir(out_link / "sub", root=out_link)
    assert (real_out / "sub").is_dir()
    assert got == out_link / "sub"
