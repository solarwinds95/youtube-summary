"""record_failure 與 main 的失敗記錄路徑（R3 + R2）。

R3：record_failure 是「記錄」，不是「閘門」。它在 main() 的 except 區塊裡被呼叫，
    若自己拋錯，就沒有任何地方接得住，使用者拿不到結束碼。
    它失敗時只印到 stderr，不拋出任何 Exception；BaseException 照常穿出。

R2：main 要認得 FetchError 的 kind。FetchError 不繼承 CLIError，
    若沒有獨立分支，它會落到 except Exception 被記成 "unknown"。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from youtube_summary import cli, local_guard
from youtube_summary.errors import CLIError

VID = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VID}"


def _rows(path: Path) -> list[dict]:
    """讀 failures.jsonl，每個非空行都必須是合法 JSON；解析失敗就讓測試紅。"""
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# ── F1–F3、F2b、F7：直接呼叫 record_failure ──────────────────────────


def test_f1_symlink_target_is_reported_not_raised(tmp_path, capsys):
    """F1（R3）：failures.jsonl 是 symlink → 不拋，印到 stderr，外部檔案不變。

    守的突變：拿掉 record_failure 的 try/except → 這裡會拋出 FetchError，必紅。
    """
    outdir = tmp_path / "out"
    outdir.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("victim-original\n", encoding="utf-8")
    (outdir / "failures.jsonl").symlink_to(victim)

    cli.record_failure(outdir, "u", "v", "err", "kind")  # 不得拋出

    assert victim.read_text(encoding="utf-8") == "victim-original\n"
    assert "無法寫入失敗記錄" in capsys.readouterr().err


def test_f2_missing_dir_is_created_and_nothing_is_reported(tmp_path, capsys):
    """F2（R3 邊界）：目錄不存在 → 照建目錄、照寫，不拋，stderr 不得有警告。

    守的突變：拿掉 mkdir → 寫入會因目錄不存在而失敗，檔案不會出現，必紅。
    """
    outdir = tmp_path / "missing" / "deeper"

    cli.record_failure(outdir, "u", "v", "err", "kind")

    assert len(_rows(outdir / "failures.jsonl")) == 1
    assert capsys.readouterr().err == ""


def test_f2b_unusable_path_does_not_raise(tmp_path, capsys):
    """F2b（R3 邊界）：outdir 的上層是一般檔案 → mkdir 失敗（路徑壞），record_failure 不拋。

    守的突變：把 mkdir 移到 try 外面 → 這裡會拋出 OSError，必紅。
    """
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")

    cli.record_failure(blocker / "out", "u", "v", "err", "kind")  # 不得拋出

    assert "無法寫入失敗記錄" in capsys.readouterr().err


def test_f3_normal_write_appends_one_parsable_line(tmp_path, capsys):
    """F3（正對照）：正常路徑 → 寫入一行可解析的 JSON，stderr 不得有警告。

    守的突變：把寫入整段拿掉 → failures.jsonl 不存在，必紅。
    """
    cli.record_failure(tmp_path, URL, VID, "錯誤訊息", "age_restricted")

    rows = _rows(tmp_path / "failures.jsonl")
    assert len(rows) == 1
    assert rows[0]["kind"] == "age_restricted"
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("exc_type", [KeyboardInterrupt, SystemExit])
def test_f7_base_exceptions_are_not_swallowed(tmp_path, monkeypatch, exc_type):
    """F7（邊界）：KeyboardInterrupt / SystemExit 必須穿出 record_failure，不被吞掉。

    R3 只接 Exception。守的突變：把 except Exception 改成 except BaseException
    或裸 except → 這裡會變綠的反面（吞掉），必紅。
    """

    def interrupted(*args, **kwargs):
        raise exc_type()

    monkeypatch.setattr(cli, "_safe_write_path", interrupted)

    with pytest.raises(exc_type):
        cli.record_failure(tmp_path, URL, VID, "err", "kind")


# ── F4–F6：經過 main() 的真實分流（沿用 conftest 的 main_env）────────


def test_f4_main_records_fetch_error_kind_not_unknown(tmp_path, monkeypatch, main_env):
    """F4（R2）：pipeline 拋 FetchError(symlink_escape) → failures.jsonl 記 symlink_escape，不是 unknown。

    pipeline 替身內真的呼叫守門函式 _safe_write_path 去寫一個 symlink，
    由真的守門函式拋出 FetchError，而不是由測試手造。
    守的突變：拿掉 main 的 `except FetchError` 分支 → kind 會變 unknown，必紅。
    """
    outdir = tmp_path / "out"
    outdir.mkdir()
    victim = tmp_path / "victim.md"
    victim.write_text("victim-original\n", encoding="utf-8")

    def pipeline_writes_through_symlink(url, opts, tmp_dir, out_dir, *, need_visual, wanted):
        # 成果資料夾是 <base>/<日期>/<標題>；base 就是本測試的 outdir（-o 的參數）。
        # 守門函式的 root 用 base 才對得上 main() 的實際呼叫方式。
        Path(out_dir).mkdir(parents=True, exist_ok=True)  # 日期子夾由 renderer 建，替身要自己來
        link = Path(out_dir) / "x.md"
        link.symlink_to(victim)
        local_guard._safe_write_path(link, root=tmp_path)  # 應在此拋出 FetchError
        raise AssertionError("守門函式沒有拋出，測試前提不成立")

    monkeypatch.setattr(cli, "run_pipeline", pipeline_writes_through_symlink)

    assert cli.main([URL, "-o", str(outdir)]) == 1
    assert [r["kind"] for r in _rows(outdir / "failures.jsonl")] == ["symlink_escape"]
    assert victim.read_text(encoding="utf-8") == "victim-original\n"


def test_f5_main_unknown_error_is_recorded_as_unknown(tmp_path, monkeypatch, main_env):
    """F5（R2 反向對照）：真正的未知錯誤（ValueError）→ 記 unknown，不被 FetchError 分支吃掉。

    守的突變：把 except Exception 裡的 "unknown" 改成別的字串 → 必紅。
    """

    def pipeline_bug(url, opts, tmp_dir, out_dir, *, need_visual, wanted):
        raise ValueError("模擬程式錯誤")

    monkeypatch.setattr(cli, "run_pipeline", pipeline_bug)

    assert cli.main([URL, "-o", str(tmp_path)]) == 1
    assert [r["kind"] for r in _rows(tmp_path / "failures.jsonl")] == ["unknown"]


@pytest.mark.parametrize("breaker", ["symlink", "directory"])
def test_f6_main_still_returns_1_when_recording_itself_fails(
    tmp_path, monkeypatch, capsys, main_env, breaker
):
    """F6（R3）：主錯誤發生後，record_failure 也寫不進去 → main 仍回 1，不拋、無 traceback。

    failures.jsonl 在 pipeline 執行途中才被換成壞東西（symlink 或目錄），
    所以入口的 symlink 掃描已經過了，失敗確實發生在記錄那一刻。
    守的突變：拿掉 record_failure 的 try/except → main 會拋出，必紅。
    """
    outdir = tmp_path / "out"
    outdir.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("victim-original\n", encoding="utf-8")

    def pipeline_breaks_log_then_fails(url, opts, tmp_dir, out_dir, *, need_visual, wanted):
        # 失敗記錄寫在 base_dir（main() 的 -o 參數），不是成果的日期子夾。
        log = outdir / "failures.jsonl"
        if breaker == "symlink":
            log.symlink_to(victim)
        else:
            log.mkdir()
        raise CLIError("主錯誤")

    monkeypatch.setattr(cli, "run_pipeline", pipeline_breaks_log_then_fails)

    rc = cli.main([URL, "-o", str(outdir)])  # 若 record_failure 拋出，這裡就會紅

    assert rc == 1
    assert victim.read_text(encoding="utf-8") == "victim-original\n"
    err = capsys.readouterr().err
    assert "無法寫入失敗記錄" in err
    assert "Traceback" not in err
