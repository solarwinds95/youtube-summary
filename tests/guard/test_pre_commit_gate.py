"""D P 系列：pre-commit gate 的有效段測試。

每條在 tmp_path 建最小 repo，執行 scripts/hooks/pre-commit，
驗證各閘門的 rc 與 stderr。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_SRC = REPO_ROOT / "scripts" / "hooks" / "pre-commit"
CHECK_FAKE = REPO_ROOT / "scripts" / "check_fake_tests.py"
CHECK_REMOVAL = REPO_ROOT / "scripts" / "check_test_removal.py"
PYPROJECT = REPO_ROOT / "pyproject.toml"


def _git(*args, check=False, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          cwd=cwd, check=check)


def _make_mini_repo(tmp_path: Path, name: str) -> Path:
    """建立最小 repo，回傳 repo 目錄。"""
    d = tmp_path / name
    _git("init", "-q", "-b", "master", str(d), check=True)
    _git("config", "user.name", "t", cwd=str(d), check=True)
    _git("config", "user.email", "t@t", cwd=str(d), check=True)
    _git("config", "commit.gpgsign", "false", cwd=str(d), check=True)

    # 目錄結構
    (d / "src").mkdir()
    (d / "tests").mkdir()
    (d / "scripts" / "hooks").mkdir(parents=True)

    # 複製真實 pyproject.toml（ruff/mypy 規則需用）
    shutil.copy(PYPROJECT, d / "pyproject.toml")
    # pytest.ini 阻止向上搜尋
    (d / "pytest.ini").write_text("[pytest]\n")
    # .gitignore 含 .venv/
    (d / ".gitignore").write_text(".venv/\n")
    # src/app.py
    (d / "src" / "app.py").write_text("x = 1\n")
    # tests/test_app.py
    (d / "tests" / "test_app.py").write_text("def test_app():\n    assert x == 1\n")
    # 複製 check_fake_tests.py 與 check_test_removal.py
    shutil.copy(CHECK_FAKE, d / "scripts" / "check_fake_tests.py")
    shutil.copy(CHECK_REMOVAL, d / "scripts" / "check_test_removal.py")
    # ci_preflight.sh 存根（exit 0）
    (d / "scripts" / "ci_preflight.sh").write_text("#!/bin/sh\nexit 0\n")
    (d / "scripts" / "ci_preflight.sh").chmod(0o755)
    # 複製 pre-commit hook
    shutil.copy(HOOK_SRC, d / "scripts" / "hooks" / "pre-commit")
    (d / "scripts" / "hooks" / "pre-commit").chmod(0o755)
    # .venv/bin/python 包裝
    venv_bin = d / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    py = sys.executable
    (venv_bin / "python").write_text(f'#!/bin/sh\nexec "{py}" "$@"\n')
    (venv_bin / "python").chmod(0o755)

    # 初始 commit
    _git("add", "-A", cwd=str(d), check=True)
    _git("commit", "-q", "--no-verify", "-m", "init", cwd=str(d), check=True)
    return d


def _run_precommit(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(repo / "scripts" / "hooks" / "pre-commit")],
        cwd=str(repo), capture_output=True, text=True,
    )


def _stage_and_commit(repo: Path, *paths):
    """git add 指定路徑，不 commit（讓 pre-commit 看到 staged 變更）。"""
    _git("add", *paths, cwd=str(repo), check=True)


# --- P08: 無暫存變更即放行 ---
def test_p08_nothing_staged_passes(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path, "p08")
    # 已有 init commit，工作樹乾淨 → 無 staged 變更
    r = _run_precommit(repo)
    assert r.returncode == 0, r.stderr


# --- P06: 缺 .venv/bin/python → 拒絕 ---
def test_p06_missing_venv_refused(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path, "p06")
    # 刪掉 .venv/bin/python
    (repo / ".venv" / "bin" / "python").unlink()
    # staged 一個檔案
    (repo / "src" / "app.py").write_text("x = 2\n")
    _stage_and_commit(repo, "src/app.py")
    r = _run_precommit(repo)
    assert r.returncode != 0, "應該因找不到 venv python 而拒絕"
    out = (r.stdout + r.stderr)
    assert "找不到能跑 ruff/mypy 的 Python" in out, (
        f"應輸出缺 venv python 訊息，實際 stdout={r.stdout!r} stderr={r.stderr!r}"
    )


# --- P05: 缺 ci_preflight.sh → 拒絕 ---
def test_p05_missing_ci_preflight_refused(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path, "p05")
    (repo / "scripts" / "ci_preflight.sh").unlink()
    (repo / "src" / "app.py").write_text("x = 2\n")
    _stage_and_commit(repo, "src/app.py")
    r = _run_precommit(repo)
    assert r.returncode != 0, "應該因缺 ci_preflight.sh 而拒絕"
    out = (r.stdout + r.stderr)
    assert "找不到" in out and "ci_preflight.sh" in out, (
        f"應輸出缺 ci_preflight 訊息，實際 stdout={r.stdout!r} stderr={r.stderr!r}"
    )


# --- P09: tests/ 有變動但缺 check_fake_tests.py → 拒絕 ---
def test_p09_missing_fake_check_refused(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path, "p09")
    (repo / "scripts" / "check_fake_tests.py").unlink()
    # 與初始內容不同，且為實質測試（非空殼、非 assert True 金絲雀）
    (repo / "tests" / "test_app.py").write_text("def test_app():\n    assert 1 + 1 == 2\n")
    _stage_and_commit(repo, "tests/test_app.py")
    r = _run_precommit(repo)
    assert r.returncode != 0, f"應該因缺 check_fake_tests.py 而拒絕，rc={r.returncode}"
    assert "找不到 scripts/check_fake_tests.py" in (r.stdout + r.stderr), (
        f"應輸出缺檢查器訊息，實際 stdout={r.stdout!r} stderr={r.stderr!r}"
    )


# --- P02: 同名 def 重複 → check_test_removal --precommit 擋 ---
def test_p02_duplicate_def_refused(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path, "p02")
    (repo / "tests" / "test_app.py").write_text(
        "def test_dup():\n    pass\n\ndef test_dup():\n    pass\n"
    )
    _stage_and_commit(repo, "tests/test_app.py")
    r = _run_precommit(repo)
    assert r.returncode != 0, "應該因同名 def 重複而拒絕"
    out = (r.stdout + r.stderr)
    assert "測試檔有重複定義" in out, (
        f"應輸出重複 def 訊息，實際 stdout={r.stdout!r} stderr={r.stderr!r}"
    )


# --- P03: 空殼測試 → check_fake_tests 擋 ---
def test_p03_empty_shell_refused(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path, "p03")
    (repo / "tests" / "test_app.py").write_text("def test_empty():\n    pass\n")
    _stage_and_commit(repo, "tests/test_app.py")
    r = _run_precommit(repo)
    assert r.returncode != 0, "應該因空殼測試而拒絕"


# --- P04: 金絲雀 — assert True 不被偵測，當前放行 ---
def test_p04_known_gap_assert_true_passes_fake_check(tmp_path: Path) -> None:
    """P04 金絲雀：已知缺口，assert True 不被 check_fake_tests 偵測。

    保持此行為；突變 p04-gap-closed-sim 應驗證它能紅。
    """
    repo = _make_mini_repo(tmp_path, "p04")
    (repo / "tests" / "test_app.py").write_text("def test_gap():\n    assert True\n")
    _stage_and_commit(repo, "tests/test_app.py")
    r = _run_precommit(repo)
    assert r.returncode == 0, f"金絲雀當前應放行，rc={r.returncode}, stderr={r.stderr}"


# --- P10: 測試消失只列出，pre-commit 不拒絕 ---
def test_p10_vanished_test_only_listed(tmp_path: Path) -> None:
    """P10：只有測試消失時，pre-commit 僅列出清單並放行（rc==0）。

    守的突變：若 `check_test_removal.py --precommit` 改成「消失即拒絕」，
    本測試必須變紅（r.returncode == 1）。
    """
    repo = _make_mini_repo(tmp_path, "p10")
    # 初始有兩個實質測試（非空殼、非 assert True 金絲雀）
    (repo / "tests" / "test_app.py").write_text(
        "def test_a():\n    assert 1 + 1 == 2\n\ndef test_b():\n    assert 2 + 2 == 4\n"
    )
    _git("add", "tests/test_app.py", cwd=str(repo), check=True)
    _git("commit", "-q", "--no-verify", "-m", "add tests", cwd=str(repo), check=True)
    # 只刪除 test_b，保留實質斷言的 test_a
    (repo / "tests" / "test_app.py").write_text(
        "def test_a():\n    assert 1 + 1 == 2\n"
    )
    _stage_and_commit(repo, "tests/test_app.py")
    r = _run_precommit(repo)
    # 消失的測試只列出不拒絕
    assert r.returncode == 0, (
        f"消失的測試只列出不拒絕，rc={r.returncode}, stdout={r.stdout!r} stderr={r.stderr!r}"
    )
    # 合併 stdout/stderr，strip 每一行後找出消失清單項目
    lines_out = [ln.strip() for ln in (r.stdout + r.stderr).splitlines()]
    vanished = [ln for ln in lines_out if ln.startswith("- tests/test_app.py::test_b")]
    assert vanished == ["- tests/test_app.py::test_b"], (
        f"消失清單應只有一項 `- tests/test_app.py::test_b`，實際：{vanished!r}"
    )
