"""cli.main() 依各格式的缺漏分流。pipeline 與 finish 由 main_env 換成記錄器。

路線由 main() 決定，這裡用 used 斷言：
  三種都在      → 什麼都不跑
  只缺 pdf/html → finish_pipeline（只補產，不重跑整條寫入流程）
  全缺          → run_pipeline
  --force       → 無視既有檔案，全部重做
"""

from youtube_summary import cli

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
VID = "dQw4w9WgXcQ"
ALL_FILES = [f"{VID}-slug.md", f"{VID}-slug.pdf", f"{VID}.html"]


def _touch(dirpath, names):
    for name in names:
        (dirpath / name).write_bytes(b"x")


def test_all_outputs_present_runs_nothing(main_env, tmp_path, capsys):
    _touch(tmp_path, ALL_FILES)
    code = cli.main([URL, "-o", str(tmp_path), "--format", "md,pdf,html"])
    assert code == 0
    assert main_env == [], f"三種都在，不該跑任何流程：{main_env}"
    assert "已完成" in capsys.readouterr().out


def test_only_md_present_takes_finish_for_pdf_and_html(main_env, tmp_path):
    _touch(tmp_path, [f"{VID}-slug.md"])
    code = cli.main([URL, "-o", str(tmp_path), "--format", "md,pdf,html"])
    assert code == 0
    assert main_env == [("finish", ["pdf", "html"])], f"應走 finish 只補 pdf/html：{main_env}"


def test_nothing_present_takes_pipeline_for_all_formats(main_env, tmp_path):
    code = cli.main([URL, "-o", str(tmp_path), "--format", "md,pdf,html"])
    assert code == 0
    assert main_env == [("pipeline", ["md", "pdf", "html"])], f"全缺應走 pipeline：{main_env}"


def test_force_redoes_everything_even_when_present(main_env, tmp_path):
    _touch(tmp_path, ALL_FILES)
    code = cli.main([URL, "-o", str(tmp_path), "--format", "md,pdf,html", "--force"])
    assert code == 0
    assert main_env == [("pipeline", ["md", "pdf", "html"])], f"--force 應全部重做：{main_env}"
