"""conftest for mutation testing (ticket 12)."""

from pathlib import Path

import pytest

core_functions_json = '{"core_functions": ["render_html", "_escape_html", "_build_chapter_section"]}'

# 測試用的假影片 id：fetch_meta 的替身會回這個值。
VID = "dQw4w9WgXcQ"


@pytest.fixture
def main_env(monkeypatch):
    """讓 cli.main() 只做分流：不碰網路、磁碟空間、視覺模型與真正的 pipeline。

    回傳 used。每次 run_pipeline 或 finish_pipeline 被呼叫就記一筆：
    ("pipeline", wanted) 或 ("finish", wanted)。測試用它斷言走了哪條路。
    """
    import youtube_summary.cli as cli

    used: list[tuple[str, list[str]]] = []

    def fake_run(url, opts, tmp_dir, out_dir, *, wanted):
        used.append(("pipeline", list(wanted)))
        return {"md": Path(out_dir) / "stub.md", "pdf": None, "html": None}

    def fake_finish(url, opts, out_dir, video_id, *, md_path, wanted):
        used.append(("finish", list(wanted)))
        return {"md": md_path, "pdf": None, "html": None}

    # main() 現在要先 fetch_meta 才知道標題（用來組「日期/標題」資料夾），
    # 且失敗記錄寫在 base_dir（日期子夾還沒建）。這兩者對「走哪條分流」無關，
    # 替身化讓既有測試維持只驗分流。
    monkeypatch.setattr(cli, "fetch_meta", lambda url: {"id": VID, "title": "stub"})
    monkeypatch.setattr(cli, "enforce_local_only", lambda c, o: None)
    monkeypatch.setattr(cli, "_sweep_stale_tmp", lambda *a, **k: 0)
    monkeypatch.setattr(cli, "_check_disk_space", lambda *a, **k: None)
    monkeypatch.setattr(cli, "run_pipeline", fake_run)
    monkeypatch.setattr(cli, "finish_pipeline", fake_finish)
    return used


@pytest.fixture(autouse=True)
def _sandbox_output_dir(monkeypatch, tmp_path):
    """沒給 -o 時，cli 的預設輸出目錄導向 tmp 沙箱，絕不寫入真實 /output。

    只豁免「這個沙箱路徑」的守門檢查。白名單本身不改，tmp_path 內容也不改，
    所以依賴 tmp_path 位於白名單之外的測試（test_local_guard、test_fetch）不受影響。
    """
    from youtube_summary import cli

    sandbox = (tmp_path / "sandbox_output").resolve()  # 不預先建立目錄
    monkeypatch.setenv("YT_OUTPUT_DIR", str(sandbox))
    real_enforce = cli.enforce_local_only

    def enforce_except_sandbox(config, output_dir):
        if Path(output_dir).resolve() == sandbox:
            return None
        return real_enforce(config, output_dir)

    monkeypatch.setattr(cli, "enforce_local_only", enforce_except_sandbox)
