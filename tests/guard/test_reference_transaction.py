"""S7: reference-transaction 保護的 pytest 橋接。

每條測試用 subprocess 跑真實 git 命令，不 mock。
repo 根目錄由測試檔位置推得；hooksPath 指向 <repo>/scripts/hooks。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_DIR = REPO_ROOT / "scripts" / "hooks"
PYTHON = ".venv/bin/python"


def _run(cmd: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=full_env,
        capture_output=True,
        text=True,
    )


def _make_repo(tmp_path: Path, name: str) -> tuple[Path, str, str]:
    """建立含兩個 commit 的 repo，回傳 (repo_dir, A_sha, B_sha)。"""
    d = tmp_path / name
    subprocess.run(["git", "init", "-q", "-b", "master", str(d)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=str(d), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=str(d), check=True, capture_output=True)
    subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=str(d), check=True, capture_output=True)
    (d / "f").write_text("a\n")
    subprocess.run(["git", "add", "f"], cwd=str(d), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "A"], cwd=str(d), check=True, capture_output=True)
    a = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(d), capture_output=True, text=True).stdout.strip()
    (d / "f").write_text("b\n")
    subprocess.run(["git", "add", "f"], cwd=str(d), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-am", "B"], cwd=str(d), check=True, capture_output=True)
    b = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(d), capture_output=True, text=True).stdout.strip()
    return d, a, b


def _hook_on(repo: Path) -> None:
    subprocess.run(["git", "config", "core.hooksPath", str(HOOK_DIR)], cwd=str(repo), check=True, capture_output=True)


def _clear_allow_env() -> dict:
    env = os.environ.copy()
    env.pop("ALLOW_REF_REWIND", None)
    return env



def _utf8_locale() -> dict[str, str]:
    """強制 C.UTF-8 並清除主機 locale / allow 變數，供子行程使用。"""
    env = os.environ.copy()
    for k in ("LC_ALL", "LC_CTYPE", "LANG",
              "ALLOW_REF_REWIND", "ALLOW_SNAPSHOT_PRUNE"):
        env.pop(k, None)
    env["LC_ALL"] = "C.UTF-8"
    return env

def test_tag_and_snapshot_rewrite_is_refused(tmp_path: Path) -> None:
    """M01 tag-protect：既有 tag 與 snapshot 向前移動被擋，ref 值不變。"""
    repo, a, b = _make_repo(tmp_path, "t01")
    subprocess.run(["git", "tag", "v1", a], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "update-ref", "refs/snapshots/s1", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    r1 = subprocess.run(["git", "update-ref", "refs/tags/v1", b], cwd=str(repo), capture_output=True)
    r2 = subprocess.run(["git", "update-ref", "refs/snapshots/s1", b], cwd=str(repo), capture_output=True)
    assert r1.returncode != 0
    assert r2.returncode != 0
    assert subprocess.run(["git", "rev-parse", "refs/tags/v1"], cwd=str(repo), capture_output=True, text=True).stdout.strip() == a
    assert subprocess.run(["git", "rev-parse", "refs/snapshots/s1"], cwd=str(repo), capture_output=True, text=True).stdout.strip() == a


def test_snapshot_and_tag_deletion_is_refused(tmp_path: Path) -> None:
    """M02 snapshot-delete-protect：update-ref -d 刪 snapshot 與 tag 都被擋，ref 仍存在。"""
    repo, a, _ = _make_repo(tmp_path, "t02")
    subprocess.run(["git", "update-ref", "refs/snapshots/s2", a], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "tag", "v2", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    r1 = subprocess.run(["git", "update-ref", "-d", "refs/snapshots/s2"], cwd=str(repo), capture_output=True)
    r2 = subprocess.run(["git", "update-ref", "-d", "refs/tags/v2"], cwd=str(repo), capture_output=True)
    assert r1.returncode != 0
    assert r2.returncode != 0
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/snapshots/s2"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/tags/v2"], cwd=str(repo), check=True, capture_output=True)


def test_current_branch_deletion_is_refused(tmp_path: Path) -> None:
    """M03 curbranch-delete-protect：update-ref -d refs/heads/master（HEAD 所指）被擋，master 仍存在。"""
    repo, _, _ = _make_repo(tmp_path, "t03")
    _hook_on(repo)
    r = subprocess.run(["git", "update-ref", "-d", "refs/heads/master"], cwd=str(repo), capture_output=True)
    assert r.returncode != 0
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/heads/master"], cwd=str(repo), check=True, capture_output=True)


def test_non_current_branch_deletion_is_logged(tmp_path: Path) -> None:
    """M04 deleted-refs-log：git branch -D side 放行，deleted-refs.log 含 refs/heads/side。"""
    repo, a, _ = _make_repo(tmp_path, "t04")
    subprocess.run(["git", "branch", "side", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "branch", "-D", "side"], cwd=str(repo), capture_output=True)
    assert r.returncode == 0
    gd_raw = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    gd = (repo / gd_raw) if not Path(gd_raw).is_absolute() else Path(gd_raw)
    log = gd / "openclaw-deleted-refs.log"
    assert log.exists()
    assert "refs/heads/side" in log.read_text()


def test_allow_rewind_other_than_one_is_refused(tmp_path: Path) -> None:
    """M05 allow-exact-one：ALLOW_REF_REWIND=0 git reset --hard <父> 被擋，HEAD 不動。"""
    repo, a, b = _make_repo(tmp_path, "t05")
    _hook_on(repo)
    env = _clear_allow_env()
    env["ALLOW_REF_REWIND"] = "0"
    r = subprocess.run(["git", "reset", "-q", "--hard", a], cwd=str(repo), env=env, capture_output=True)
    assert r.returncode != 0
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert head == b


def test_allow_rewind_one_is_logged(tmp_path: Path) -> None:
    """M06 overrides-log：ALLOW_REF_REWIND=1 git reset --hard <父> 放行，HEAD 移動；overrides.log 含 master。"""
    repo, a, b = _make_repo(tmp_path, "t06")
    _hook_on(repo)
    env = _clear_allow_env()
    env["ALLOW_REF_REWIND"] = "1"
    r = subprocess.run(["git", "reset", "-q", "--hard", a], cwd=str(repo), env=env, capture_output=True)
    assert r.returncode == 0
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert head == a
    gd_raw = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    gd = (repo / gd_raw) if not Path(gd_raw).is_absolute() else Path(gd_raw)
    log = gd / "openclaw-overrides.log"
    assert log.exists()
    assert "refs/heads/master" in log.read_text()


def test_sibling_rewrite_with_explicit_old_is_refused(tmp_path: Path) -> None:
    """M08 amend-marker-bind：同父 docs-only 兄弟，update-ref refs/heads/master <S> <D1>（給 old）被擋，master 不動。"""
    repo, a, b = _make_repo(tmp_path, "t07")
    # 建立與 B 同父的兄弟 commit S
    tree = subprocess.run(["git", "write-tree"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    s = subprocess.run(["git", "commit-tree", tree, "-p", a, "-m", "sibling"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "reset", "-q", "--hard", b], cwd=str(repo), capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "update-ref", "refs/heads/master", s, b], cwd=str(repo), capture_output=True)
    assert r.returncode != 0
    master = subprocess.run(["git", "rev-parse", "master"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert master == b


def test_branch_force_without_old_is_refused(tmp_path: Path) -> None:
    """M07 stdin-zero-old：git branch -f side <父>（side 非當前分支，不給 old）被擋；side 不動。"""
    repo, a, b = _make_repo(tmp_path, "t08")
    subprocess.run(["git", "branch", "side", b], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "branch", "-f", "side", a], cwd=str(repo), env=_utf8_locale(), capture_output=True)
    assert r.returncode != 0
    out = (r.stdout or b"") + (r.stderr or b"")
    text = out.decode("utf-8", errors="replace")
    assert "拒絕" in text, f"訊息被吞：{text!r}"
    assert "side" in text, f"ref 名稱缺失：{text!r}"
    assert "unbound variable" not in text, f"殘破輸出：{text!r}"
    side = subprocess.run(["git", "rev-parse", "side"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert side == b


def test_prepared_phase_refuses_rewind(tmp_path: Path) -> None:
    """M09 prepared-phase：直接以 stdin <D1> <B0> refs/heads/master 餵 prepared 階段，rc != 0。"""
    repo, a, b = _make_repo(tmp_path, "t09")
    hook = HOOK_DIR / "reference-transaction"
    r = subprocess.run(
        ["sh", str(hook), "prepared"],
        input=f"{b} {a} refs/heads/master\n".encode(),
        cwd=str(repo),
        capture_output=True,
    )
    assert r.returncode != 0


def test_symbolic_ref_switch_is_allowed(tmp_path: Path) -> None:
    """M10 symref-skip：git symbolic-ref HEAD refs/heads/side 放行，HEAD 切到 side。"""
    repo, a, _ = _make_repo(tmp_path, "t10")
    subprocess.run(["git", "branch", "side", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "symbolic-ref", "HEAD", "refs/heads/side"], cwd=str(repo), capture_output=True)
    assert r.returncode == 0
    cur = subprocess.run(["git", "symbolic-ref", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert cur == "refs/heads/side"

def test_snapshot_delete_allowed_with_prune_flag(tmp_path: Path) -> None:
    """T1 prune-flag-exact：ALLOW_SNAPSHOT_PRUNE=1 刪 refs/snapshots/x 放行，並寫入 DELLOG。"""
    repo, a, _ = _make_repo(tmp_path, "t13")
    subprocess.run(["git", "update-ref", "refs/snapshots/x", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    env = os.environ.copy()
    env["ALLOW_SNAPSHOT_PRUNE"] = "1"
    r = subprocess.run(["git", "update-ref", "-d", "refs/snapshots/x"], cwd=str(repo), env=env, capture_output=True)
    assert r.returncode == 0
    gd_raw = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    gd = (repo / gd_raw) if not Path(gd_raw).is_absolute() else Path(gd_raw)
    log = gd / "openclaw-deleted-refs.log"
    assert log.exists()
    assert "refs/snapshots/x" in log.read_text()


def test_snapshot_delete_refused_without_prune_flag(tmp_path: Path) -> None:
    """T1 no-flag：不設 ALLOW_SNAPSHOT_PRUNE 刪 snapshot 被擋，ref 仍在。"""
    repo, a, _ = _make_repo(tmp_path, "t14")
    subprocess.run(["git", "update-ref", "refs/snapshots/y", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    r = subprocess.run(["git", "update-ref", "-d", "refs/snapshots/y"], cwd=str(repo), env=_utf8_locale(), capture_output=True)
    assert r.returncode != 0
    out = (r.stdout or b"") + (r.stderr or b"")
    text = out.decode("utf-8", errors="replace")
    assert "不可刪除" in text, f"訊息被吞：{text!r}"
    assert "ALLOW_SNAPSHOT_PRUNE=1" in text, f"訊息被吞：{text!r}"
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/snapshots/y"], cwd=str(repo), check=True, capture_output=True)


def test_prune_flag_does_not_allow_tag_delete(tmp_path: Path) -> None:
    """T1 tag-leak：ALLOW_SNAPSHOT_PRUNE=1 刪 tag v3 仍被擋，tag 不動。"""
    repo, a, _ = _make_repo(tmp_path, "t15")
    subprocess.run(["git", "tag", "v3", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    env = os.environ.copy()
    env["ALLOW_SNAPSHOT_PRUNE"] = "1"
    r = subprocess.run(["git", "update-ref", "-d", "refs/tags/v3"], cwd=str(repo), env=env, capture_output=True)
    assert r.returncode != 0
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/tags/v3"], cwd=str(repo), check=True, capture_output=True)


def test_prune_flag_requires_exact_one(tmp_path: Path) -> None:
    """T1 exact-value：ALLOW_SNAPSHOT_PRUNE=0 與 =yes 刪 snapshot 都被擋。"""
    repo, a, _ = _make_repo(tmp_path, "t16")
    subprocess.run(["git", "update-ref", "refs/snapshots/z0", a], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "update-ref", "refs/snapshots/z1", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    for val in ("0", "yes"):
        env = os.environ.copy()
        env["ALLOW_SNAPSHOT_PRUNE"] = val
        r0 = subprocess.run(["git", "update-ref", "-d", f"refs/snapshots/z{0 if val == '0' else 1}"], cwd=str(repo), env=env, capture_output=True)
        assert r0.returncode != 0
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/snapshots/z0"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/snapshots/z1"], cwd=str(repo), check=True, capture_output=True)


def test_prune_flag_does_not_allow_snapshot_rewrite(tmp_path: Path) -> None:
    """T1 no-rewrite：ALLOW_SNAPSHOT_PRUNE=1 移動既有 snapshot s4 仍被擋。"""
    repo, a, b = _make_repo(tmp_path, "t17")
    subprocess.run(["git", "update-ref", "refs/snapshots/s4", a], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    env = os.environ.copy()
    env["ALLOW_SNAPSHOT_PRUNE"] = "1"
    r = subprocess.run(["git", "update-ref", "refs/snapshots/s4", b], cwd=str(repo), env=env, capture_output=True)
    assert r.returncode != 0
    cur = subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/snapshots/s4"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert cur == a


def test_allow_rewind_one_does_not_bypass_src_trailer_check(tmp_path: Path) -> None:
    """C1 R11：ALLOW_REF_REWIND=1 也擋住 src/ 改動但無 trailer 的回退。"""
    repo, a, b = _make_repo(tmp_path, "c1")
    # 建立與 B 同父的兄弟 commit S，改 src/app.py（無 trailer）
    subprocess.run(["git", "reset", "-q", "--hard", a], cwd=str(repo), check=True, capture_output=True)
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("x=1\n")
    subprocess.run(["git", "add", "src/app.py"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "sibling src"], cwd=str(repo), check=True, capture_output=True)
    s_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    # 回到 B，再開 hook 做 update-ref
    subprocess.run(["git", "reset", "-q", "--hard", b], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    env = os.environ.copy()
    env["ALLOW_REF_REWIND"] = "1"
    r = subprocess.run(
        ["git", "update-ref", "refs/heads/master", s_sha], cwd=str(repo), env=env, capture_output=True,
    )
    assert r.returncode != 0
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert head == b
    assert "改了 src/" in r.stderr.decode()


def test_expired_marker_blocks_no_verify_amend(tmp_path: Path) -> None:
    """C2 R15：過期 marker 擋住 --no-verify --amend，HEAD 不動。"""
    repo, a, b = _make_repo(tmp_path, "c2")
    # 修改 f（非 src），stage
    (repo / "f").write_text("c\n")
    subprocess.run(["git", "add", "f"], cwd=str(repo), check=True, capture_output=True)
    _hook_on(repo)
    # 用 commit-msg 寫入 marker（validated=0）
    msg_file = repo / "COMMIT_EDITMSG"
    now = int(__import__("time").time())
    msg_file.write_text(f"amend f\n\nts={now}\n")
    r0 = subprocess.run(
        ["/bin/sh", str(HOOK_DIR / "commit-msg"), str(msg_file)],
        cwd=str(repo), capture_output=True,
    )
    assert r0.returncode == 0, r0.stderr
    # 用 Python 把 marker 的 ts 改為 now-300（過期，超過 120 秒）
    import re as _re
    mark = repo / ".git" / "openclaw-commit-in-progress"
    mtext = mark.read_text()
    mtext2 = _re.sub(r"^ts=.*$", f"ts={now - 300}", mtext, count=1, flags=_re.M)
    mark.write_text(mtext2)
    # --no-verify --amend 應被擋
    r = subprocess.run(
        ["git", "commit", "--no-verify", "--amend", "-m", "amend f"],
        cwd=str(repo), capture_output=True,
    )
    assert r.returncode != 0
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()
    assert head == b
    assert "回退" in r.stderr.decode()
