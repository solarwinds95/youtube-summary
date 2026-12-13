from __future__ import annotations

import os
import subprocess
from pathlib import Path

# tests/guard/test_hook_leaves.py
#   → parents[1] = tests/  → parents[2] = repo root (yt_summary)
REPO = Path(__file__).resolve().parents[2]
COMMIT_MSG = str(REPO / "scripts/hooks/commit-msg")


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          cwd=cwd or REPO)


def _base_env() -> dict:
    """PATH 不含 openclaw，只有系統路徑。"""
    env = os.environ.copy()
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    return env


def _make_repo(tmp_path: Path) -> Path:
    """建立有 staged src/ 變更的 git repo，並 symlink 需要的 scripts。"""
    subprocess.run(["git", "init"], cwd=tmp_path, check=True,
                   capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=tmp_path,
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path,
                   check=True, capture_output=True)

    # 初始 commit
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x=1\n")
    subprocess.run(["git", "add", "src/a.py"], cwd=tmp_path, check=True,
                   capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True,
                   capture_output=True)

    # 修改並 stage（讓 MODE=normal，有 staged src/ 變更）
    (tmp_path / "src" / "a.py").write_text("x=2\n")
    subprocess.run(["git", "add", "src/a.py"], cwd=tmp_path, check=True,
                   capture_output=True)

    # symlink 需要的 scripts（commit-msg 經 $TOP/scripts/... 引用）
    (tmp_path / "scripts").mkdir(exist_ok=True)
    for name in ["check_review_record.py", "check_test_removal.py"]:
        (tmp_path / "scripts" / name).symlink_to(
            REPO / "scripts" / name)

    return tmp_path


def _run_commit_msg(msg_file: Path, repo: Path, env: dict):
    return subprocess.run(["/bin/sh", COMMIT_MSG, str(msg_file)],
                          capture_output=True, text=True, env=env,
                          cwd=repo)


def test_write_tree_failure_refused(tmp_path):
    """commit-msg hook 必須拒絕 git write-tree 失敗（fail-closed）。"""
    repo = _make_repo(tmp_path)
    # 損毀索引，讓 git write-tree 回 rc=128
    (repo / ".git" / "index").write_text("garbage")

    msg_file = repo / "COMMIT_EDITMSG"
    msg_file.write_text("test message\n")

    env = _base_env()
    result = _run_commit_msg(msg_file, repo, env)

    assert result.returncode != 0
    assert "git write-tree 失敗" in result.stderr


def test_interpret_trailers_failure_refused(tmp_path):
    """commit-msg hook 必須拒絕 git interpret-trailers 失敗（fail-closed）。"""
    repo = _make_repo(tmp_path)
    # 指向不存在的 commit message 檔，讓 interpret-trailers 無法解枀
    msg_file = repo / "NOT_EXIST_COMMIT_EDITMSG"

    env = _base_env()
    result = _run_commit_msg(msg_file, repo, env)

    assert result.returncode != 0
    assert "無法解析 commit message trailer" in result.stderr


def _make_test_repo(tmp_path: Path, test_content: str) -> Path:
    """建立有初始 commit 的 repo，tests/test_x.py 裡是 test_content。"""
    subprocess.run(["git", "init"], cwd=tmp_path, check=True,
                   capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=tmp_path,
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path,
                   check=True, capture_output=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text(test_content)
    subprocess.run(["git", "add", "tests/test_x.py"], cwd=tmp_path, check=True,
                   capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True,
                   capture_output=True)
    # symlink 需要的 scripts（commit-msg 經 $TOP/scripts/... 引用）
    (tmp_path / "scripts").mkdir(exist_ok=True)
    for name in ["check_review_record.py", "check_test_removal.py"]:
        (tmp_path / "scripts" / name).symlink_to(
            REPO / "scripts" / name)
    return tmp_path


def _make_fake_openclaw(tmp_path: Path) -> str:
    """建立假 openclaw，對任何 --run 查詢都回該 runId 的 succeeded。"""
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    fake = bindir / "openclaw"
    script = """#!/bin/sh
RUN_ID=""
NEXT=0
for arg in "$@"; do
    if [ $NEXT -eq 1 ]; then
        RUN_ID="$arg"
        NEXT=0
    elif [ "$arg" = "--run" ]; then
        NEXT=1
    fi
done
if [ -n "$RUN_ID" ]; then
    echo '{"events":[{"action":"agent.run.finished","status":"succeeded","sessionKey":"agent:main:subagent:xyz","runId":"'"$RUN_ID"'"}]}'
else
    echo '{}'
fi
exit 0
"""
    fake.write_text(script)
    fake.chmod(0o755)
    return str(bindir)


def _write_reviews(repo: Path, tree: str, impl_run: str) -> None:
    """寫入一筆 PASS 審查紀錄，授權 impl_run 對 tree 提交。"""
    import json
    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    record = {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": "66666666-7777-8888-9999-aaaaaaaaaaaa",
        "implementer_run": impl_run,
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl",
    }
    reviews.write_text(json.dumps(record) + "\n")


def _current_tree(repo: Path) -> str:
    r = subprocess.run(["git", "write-tree"], cwd=repo, capture_output=True,
                       text=True, check=True)
    return r.stdout.strip()


def test_test_removal_undeclared_refused(tmp_path):
    """移除測試但沒宣告 Removes-Test → 拒絕。"""
    repo = _make_test_repo(tmp_path,
                           "def test_a():\n    pass\n\ndef test_b():\n    pass\n")
    (repo / "tests" / "test_x.py").write_text("def test_a():\n    pass\n")
    subprocess.run(["git", "add", "tests/test_x.py"], cwd=repo, check=True,
                   capture_output=True)
    tree = _current_tree(repo)
    fake_dir = _make_fake_openclaw(tmp_path)
    env = _base_env()
    env["PATH"] = f"{fake_dir}:/usr/bin:/bin:/usr/sbin:/sbin"
    _write_reviews(repo, tree, "11111111-2222-3333-4444-555555555551")
    msg_file = repo / "COMMIT_EDITMSG"
    msg_file.write_text(
        f"commit message\n\nDelegated-By: 11111111-2222-3333-4444-555555555551\n"
        f"Reviewed-Tree: {tree}\n"
    )
    result = _run_commit_msg(msg_file, repo, env)
    assert "消失未宣告：tests/test_x.py::test_b" in result.stderr


def test_test_removal_declared_passes(tmp_path):
    """正確宣告 Removes-Test → 放行。"""
    repo = _make_test_repo(tmp_path,
                           "def test_a():\n    pass\n\ndef test_b():\n    pass\n")
    (repo / "tests" / "test_x.py").write_text("def test_a():\n    pass\n")
    subprocess.run(["git", "add", "tests/test_x.py"], cwd=repo, check=True,
                   capture_output=True)
    tree = _current_tree(repo)
    fake_dir = _make_fake_openclaw(tmp_path)
    env = _base_env()
    env["PATH"] = f"{fake_dir}:/usr/bin:/bin:/usr/sbin:/sbin"
    _write_reviews(repo, tree, "11111111-2222-3333-4444-555555555551")
    msg_file = repo / "COMMIT_EDITMSG"
    msg_file.write_text(
        f"commit message\n\nDelegated-By: 11111111-2222-3333-4444-555555555551\n"
        f"Reviewed-Tree: {tree}\nRemoves-Test: tests/test_x.py::test_b\n"
    )
    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode == 0


def test_amend_mode_uses_parent_as_base(tmp_path):
    """amend 時基準是父 commit：HEAD^ → HEAD。"""
    repo = _make_test_repo(tmp_path,
                           "def test_a():\n    pass\n\ndef test_b():\n    pass\n")
    # 第二個 commit：移除 test_b 並正確宣告（這會是 HEAD）
    (repo / "tests" / "test_x.py").write_text("def test_a():\n    pass\n")
    subprocess.run(["git", "add", "tests/test_x.py"], cwd=repo, check=True,
                   capture_output=True)
    subprocess.run(["git", "commit", "-m",
                    "remove test_b\n\nRemoves-Test: tests/test_x.py::test_b\n"],
                   cwd=repo, check=True, capture_output=True)
    # 現在 index == HEAD tree，HEAD 有 tests/ 變更 vs parent → MODE=amend
    # 嘗試 amend，訊息不宣告 test_b 移除 → 應被拒
    tree = _current_tree(repo)
    fake_dir = _make_fake_openclaw(tmp_path)
    env = _base_env()
    env["PATH"] = f"{fake_dir}:/usr/bin:/bin:/usr/sbin:/sbin"
    _write_reviews(repo, tree, "11111111-2222-3333-4444-555555555551")
    msg_file = repo / "COMMIT_EDITMSG"
    msg_file.write_text(
        f"amend message\n\nDelegated-By: 11111111-2222-3333-4444-555555555551\n"
        f"Reviewed-Tree: {tree}\n"
    )
    result = _run_commit_msg(msg_file, repo, env)
    assert "消失未宣告：tests/test_x.py::test_b" in result.stderr


def test_stale_declaration_refused(tmp_path):
    """宣告未實際移除的測試（過期宣告）→ 拒絕。

    base 含 test_a 與 test_b，兩者都保留，
    但 commit message 宣告 Removes-Test: test_b
    → declared - missing = {test_b} → 過期宣告。

    守 MUTATE D-stale。
    """
    repo = _make_test_repo(
        tmp_path, "def test_a():\n    pass\n\ndef test_b():\n    pass\n")
    # 只改內容（加註解），test_b 必須保留 —— 否則就不是「過期宣告」了
    (repo / "tests" / "test_x.py").write_text(
        "def test_a():\n    pass\n\ndef test_b():\n    pass\n# note\n")
    subprocess.run(["git", "add", "tests/test_x.py"], cwd=repo, check=True,
                   capture_output=True)
    tree = _current_tree(repo)
    fake_dir = _make_fake_openclaw(tmp_path)
    env = _base_env()
    env["PATH"] = f"{fake_dir}:/usr/bin:/bin:/usr/sbin:/sbin"
    _write_reviews(repo, tree, "11111111-2222-3333-4444-555555555551")
    msg_file = repo / "COMMIT_EDITMSG"
    msg_file.write_text(
        f"commit message\n\nDelegated-By: 11111111-2222-3333-4444-555555555551\n"
        f"Reviewed-Tree: {tree}\nRemoves-Test: tests/test_x.py::test_b\n"
    )
    result = _run_commit_msg(msg_file, repo, env)
    assert "過期宣告（實際未消失）" in result.stderr


def test_non_ascii_test_removal_refused(tmp_path):
    """C3：非 ASCII 測試檔被移除但未宣告 Removes-Test → 拒絕。

    守 MUTATE：非 ASCII 檔名不會被 git 加引號漏檢（-z）。
    """
    subprocess.run(["git", "init"], cwd=tmp_path, check=True,
                   capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=tmp_path,
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path,
                   check=True, capture_output=True)

    (tmp_path / "tests").mkdir()
    nonascii = tmp_path / "tests" / "test_非ASCII測試.py"
    content = "def test_mv():\n    pass\n"
    nonascii.write_text(content)
    subprocess.run(["git", "add", str(nonascii)], cwd=tmp_path, check=True,
                   capture_output=True)
    subprocess.run(["git", "commit", "-m", "init nonascii test"], cwd=tmp_path,
                   check=True, capture_output=True)

    # 移除該檔案（git rm，讓索引反映消失）
    subprocess.run(["git", "rm", "--quiet", str(nonascii)], cwd=tmp_path,
                   check=True, capture_output=True)

    # symlink 需要的 scripts（commit-msg 經 $TOP/scripts/... 引用）
    (tmp_path / "scripts").mkdir(exist_ok=True)
    for name in ["check_review_record.py", "check_test_removal.py"]:
        (tmp_path / "scripts" / name).symlink_to(
            REPO / "scripts" / name)

    tree = _current_tree(tmp_path)
    fake_dir = _make_fake_openclaw(tmp_path)
    env = _base_env()
    env["PATH"] = f"{fake_dir}:/usr/bin:/bin:/usr/sbin:/sbin"
    _write_reviews(tmp_path, tree, "11111111-2222-3333-4444-555555555551")
    msg_file = tmp_path / "COMMIT_EDITMSG"
    lines = [
        "commit message",
        "",
        "Delegated-By: 11111111-2222-3333-4444-555555555551",
        f"Reviewed-Tree: {tree}",
    ]
    msg_file.write_text("\n".join(lines) + "\n")
    result = _run_commit_msg(msg_file, tmp_path, env)
    assert result.returncode != 0
    expected = "消失未宣告：tests/test_非ASCII測試.py::test_mv"
    assert expected in result.stderr, f"not found in: {result.stderr!r}"
