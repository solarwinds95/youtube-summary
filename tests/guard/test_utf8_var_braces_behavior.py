"""F1 行為測試：UTF-8 locale 下，$VAR 接非 ASCII 不得吞掉拒絕訊息。

每條子行程明確設 LC_ALL=C.UTF-8，並清除主機的 LC_*、LANG、ALLOW_*。
斷言：stderr 能被嚴格 UTF-8 解碼、含預期中文訊息、不含「unbound」。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_DIR = REPO_ROOT / "scripts" / "hooks"
PYTHON = ".venv/bin/python"

# 全形字元（非 ASCII，U+FF08 左括號、U+FF1A 全形冒號）
FULLWIDTH_LPAREN = "（"
FULLWIDTH_COLON = "："


def _utf8_env() -> dict[str, str]:
    """回傳強制 C.UTF-8、並清除主機 locale / allow 變數的環境。"""
    env = os.environ.copy()
    for k in ("LC_ALL", "LC_CTYPE", "LANG", "ALLOW_REF_REWIND",
              "ALLOW_SNAPSHOT_PRUNE"):
        env.pop(k, None)
    env["LC_ALL"] = "C.UTF-8"
    return env


def _run(cmd: list[str], cwd: Path, env: dict | None = None,
         input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    full_env = _utf8_env()
    if env:
        full_env.update(env)
    return subprocess.run(
        cmd, cwd=str(cwd), env=full_env,
        capture_output=True, input=input_bytes,
    )


def _make_repo(tmp_path: Path, name: str) -> tuple[Path, str, str]:
    """建立含兩個 commit 的 repo，回傳 (repo_dir, A_sha, B_sha)。"""
    d = tmp_path / name
    subprocess.run(["git", "init", "-q", "-b", "master", str(d)],
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=str(d),
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=str(d),
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=str(d),
                   check=True, capture_output=True)
    (d / "f").write_text("a\n")
    subprocess.run(["git", "add", "f"], cwd=str(d), check=True,
                   capture_output=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "A"],
                   cwd=str(d), check=True, capture_output=True)
    a = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(d),
                       capture_output=True, text=True).stdout.strip()
    (d / "f").write_text("b\n")
    subprocess.run(["git", "add", "f"], cwd=str(d), check=True,
                   capture_output=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-am", "B"],
                   cwd=str(d), check=True, capture_output=True)
    b = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(d),
                       capture_output=True, text=True).stdout.strip()
    return d, a, b


def _hook_on(repo: Path) -> None:
    subprocess.run(["git", "config", "core.hooksPath", str(HOOK_DIR)],
                   cwd=str(repo), check=True, capture_output=True)


def _stderr_text(r: subprocess.CompletedProcess) -> str:
    """嚴格 UTF-8 解碼 stderr；殘缺位元組即失敗（UnicodeDecodeError）。"""
    return r.stderr.decode("utf-8")  # 不可錯誤：殘缺位元組會拋


def test_snapshot_delete_message_survives_utf8_locale(tmp_path: Path) -> None:
    """刪快照 → stderr 含「不可刪除 refs/snapshots/s1」，不含 unbound。"""
    repo, a, _ = _make_repo(tmp_path, "t-snap")
    subprocess.run(["git", "update-ref", "refs/snapshots/s1", a], cwd=str(repo),
                   check=True, capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "update-ref", "-d", "refs/snapshots/s1"],
                       cwd=str(repo), capture_output=True, env=_utf8_env())
    err = _stderr_text(r)
    assert r.returncode != 0
    assert "不可刪除" in err, f"stderr: {err!r}"
    assert "unbound variable" not in err, f"stderr: {err!r}"


def test_tag_delete_message_survives_utf8_locale(tmp_path: Path) -> None:
    """刪 tag → stderr 含「不可刪除 refs/tags/v1.0」，不含 unbound。（對照組）"""
    repo, a, _ = _make_repo(tmp_path, "t-tag")
    subprocess.run(["git", "tag", "v1.0", a], cwd=str(repo),
                   check=True, capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "update-ref", "-d", "refs/tags/v1.0"],
                       cwd=str(repo), capture_output=True, env=_utf8_env())
    err = _stderr_text(r)
    assert r.returncode != 0
    assert "不可刪除" in err, f"stderr: {err!r}"
    assert "unbound variable" not in err, f"stderr: {err!r}"


def test_rewind_message_survives_utf8_locale(tmp_path: Path) -> None:
    """一般回退（非 amend）→ stderr 含「回退 refs/heads/master」，不含 unbound。"""
    repo, a, b = _make_repo(tmp_path, "t-rewind")
    _hook_on(repo)
    env = _utf8_env()
    # 一般回退：把 master 拉回到父 commit（非 amend 分支）
    r = subprocess.run(["git", "reset", "-q", "--hard", a], cwd=str(repo),
                       env=env, capture_output=True)
    err = _stderr_text(r)
    assert r.returncode != 0, f"expected non-zero rc, stderr: {err!r}"
    assert "回退" in err, f"stderr: {err!r}"
    # 完整訊息：含箭頭與新舊 sha（未被 unbound variable 截斷）
    assert " -> " in err, f"stderr: {err!r}"
    assert "unbound variable" not in err, f"stderr: {err!r}"


def test_precommit_log_dir_failure_message_survives_utf8_locale(tmp_path: Path) -> None:
    """pre-commit：把 yt-precommit 換成普通檔案使 mkdir 失敗 → stderr 含完整訊息。"""
    repo, a, b = _make_repo(tmp_path, "t-precommit")
    _hook_on(repo)
    # 建立一個 side 分支並暫存變更，觸發 pre-commit
    subprocess.run(["git", "branch", "side", a], cwd=str(repo),
                   check=True, capture_output=True)
    subprocess.run(["git", "checkout", "-q", "side"], cwd=str(repo),
                   check=True, capture_output=True)
    (repo / "f").write_text("c\n")
    subprocess.run(["git", "add", "f"], cwd=str(repo), check=True,
                   capture_output=True)
    # 將 git-common-dir 下的 yt-precommit 換成普通檔案，使 mkdir 失敗
    gd_raw = subprocess.run(["git", "rev-parse", "--git-common-dir"],
                            cwd=str(repo), capture_output=True, text=True).stdout.strip()
    gd = (repo / gd_raw) if not Path(gd_raw).is_absolute() else Path(gd_raw)
    yt_precommit = gd / "yt-precommit"
    if yt_precommit.exists():
        yt_precommit.unlink()
    yt_precommit.write_text("blocker\n")
    r = subprocess.run(["git", "commit", "-q", "-m", "side change"],
                       cwd=str(repo), env=_utf8_env(), capture_output=True)
    err = _stderr_text(r)
    assert r.returncode != 0, f"expected non-zero rc, stderr: {err!r}"
    assert "無法建立日誌目錄" in err, f"stderr: {err!r}"
    assert "yt-precommit" in err, f"stderr: {err!r}"
    assert "fail-closed" in err, f"stderr: {err!r}"
    assert "unbound variable" not in err, f"stderr: {err!r}"
