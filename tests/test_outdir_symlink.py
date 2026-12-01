"""outdir 本身是 symlink 時的行為。

守的突變：
  N1  _output_dir_is_allowed 拿掉 realpath → 指向白名單外的 symlink 會被放行
  N2  _output_dir_is_allowed 用 startswith 而不用 os.sep 邊界 → ai_workspace_evil 通過

為什麼需要：`_output_dir_is_allowed` 早就用 realpath 比對，但沒有測試釘住
「outdir 本身是 symlink」這個情況。SEC-05 會在啟動時拒絕 symlink 的 outdir，
但 `check_local_only` 是另一道獨立的防線，它必須自己也是對的——
如果 SEC-05 哪天被繞過或調整，這道不能一起鬆。
"""

import youtube_summary.local_guard as lg

def _with_whitelist(monkeypatch, allowed):
    monkeypatch.setattr(lg, "ALLOWED_OUTPUT_DIRS", allowed)

def test_symlinked_outdir_pointing_outside_is_rejected(tmp_path, monkeypatch):
    """outdir 是 symlink，指向白名單外 → 拒絕。守 N1。"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "link_out"
    link.symlink_to(outside, target_is_directory=True)

    _with_whitelist(monkeypatch, (str(allowed),))
    violations = lg.check_local_only({"providers": []}, str(link))

    assert any("not in allowed output dirs" in v for v in violations), (
        f"指向白名單外的 symlink 應被拒絕，得 {violations}"
    )

def test_symlinked_outdir_pointing_inside_is_rejected(tmp_path, monkeypatch):
    """outdir 是 symlink，解析後在白名單內 → 仍拒絕。

    SEC-05 撤銷了 A5 例外（「不許用 symlink」）。這條把兩道防線的行為對齊：
    即使 realpath 落在白名單內，只要是 symlink 就不接受。
    """
    real = tmp_path / "allowed" / "real_out"
    real.mkdir(parents=True)
    link = tmp_path / "link_out"
    link.symlink_to(real, target_is_directory=True)

    _with_whitelist(monkeypatch, (str(tmp_path / "allowed"),))
    violations = lg.check_local_only({"providers": []}, str(link))

    assert any("symlink" in v.lower() for v in violations), (
        f"symlink 的 outdir 應被拒絕，得 {violations}"
    )

def test_prefix_attack_is_rejected(tmp_path, monkeypatch):
    """白名單前綴攻擊：ai_workspace_evil 不得通過。守 N2。"""
    allowed = tmp_path / "ai_workspace"
    allowed.mkdir()
    evil = tmp_path / "ai_workspace_evil"
    evil.mkdir()

    _with_whitelist(monkeypatch, (str(allowed),))
    violations = lg.check_local_only({"providers": []}, str(evil))

    assert any("not in allowed output dirs" in v for v in violations), (
        f"前綴攻擊應被拒絕，得 {violations}"
    )

def test_real_dir_inside_whitelist_passes(tmp_path, monkeypatch):
    """正對照：真目錄在白名單內 → 通過。防止修過頭。"""
    allowed = tmp_path / "allowed"
    allowed.mkdir()

    _with_whitelist(monkeypatch, (str(allowed),))
    assert lg.check_local_only({"providers": []}, str(allowed)) == []
