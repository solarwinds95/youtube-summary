"""S4 決策層 commit 測試（D 類）。

驗證 commit-msg 的決策層判定，使用注入的 fake Gateway（openclaw 替身）
模擬 Gateway 行為，不呼叫真實 openclaw。涵蓋 D 類的 C 系列與
R13b/R14/R16 的決策部分。

測試項目：
  1. 完整成功路徑：寫紀錄 → commit 成功（fixture gateway）
  2. 缺審查紀錄 → commit 被拒（純文字階段，不需 Gateway）
  3. 審查者=實作者 → 被拒（兩層：run 與 session）
  4. 紀錄非 PASS → 被拒（純文字階段，不需 Gateway）
  5. Delegated-By 的 run 不存在 → 被拒（Gateway 階段）
  6. 無 Gateway 環境下，前五項的拒絕訊息皆為純文字階段訊息，
     不是「找不到 openclaw」
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

# tests/guard/test_review_flow_e2e.py
#   → parents[1] = tests/  → parents[2] = repo root (yt_summary)
REPO = Path(__file__).resolve().parents[2]
COMMIT_MSG = str(REPO / "scripts/hooks/commit-msg")

RUN_ID_IMPL = "11111111-2222-3333-4444-555555555555"
RUN_ID_REV = "66666666-7777-8888-9999-aaaaaaaaaaaa"
RUN_ID_MISSING = "00000000-0000-4000-8000-000000000001"


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          cwd=cwd or REPO)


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


def _write_msg(repo: Path, content: str) -> Path:
    p = repo / "COMMIT_EDITMSG"
    p.write_text(content)
    return p


def _current_tree(repo: Path) -> str:
    r = subprocess.run(["git", "write-tree"], cwd=repo, capture_output=True,
                       text=True, check=True)
    return r.stdout.strip()


def _base_env() -> dict:
    """PATH 不含 openclaw，只有系統路徑。"""
    env = os.environ.copy()
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    return env


def _run_commit_msg(msg_file: Path, repo: Path, env: dict):
    return subprocess.run(["/bin/sh", COMMIT_MSG, str(msg_file)],
                          capture_output=True, text=True, env=env,
                          cwd=repo)


def _make_fake_openclaw(tmp_path: Path, log_file: str,
                        impl_ok: bool = True, rev_ok: bool = True) -> str:
    """建立會記錄呼叫的 fake openclaw，回傳其目錄路徑。

    對已知 run_id 回傳 finished+succeeded，其餘回傳空 events。
    impl_ok=False 時，Delegated-By run 回傳空事件（模擬 run 不存在）。
    """
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    fake = bindir / "openclaw"

    # 建立 JSON response 檔案，避免 shell 引號層次問題
    impl_resp = bindir / "impl_response.json"
    rev_resp = bindir / "rev_response.json"

    if impl_ok:
        impl_data = {
            "events": [{
                "action": "agent.run.finished",
                "status": "succeeded",
                "sessionKey": "agent:main:subagent:xyz",
                "runId": RUN_ID_IMPL,
            }]
        }
    else:
        impl_data = {"events": []}

    if rev_ok:
        rev_data = {
            "events": [{
                "action": "agent.run.finished",
                "status": "succeeded",
                "sessionKey": "agent:main:subagent:abc",
                "runId": RUN_ID_REV,
            }]
        }
    else:
        rev_data = {"events": []}

    impl_resp.write_text(json.dumps(impl_data))
    rev_resp.write_text(json.dumps(rev_data))

    script = f"""#!/bin/sh
echo "$@" >> {log_file}
if echo "$@" | grep -q -- "--run"; then
    case "$@" in
        *{RUN_ID_IMPL}*)
            cat {impl_resp}
            ;;
        *{RUN_ID_REV}*)
            cat {rev_resp}
            ;;
        *)
            echo '{{"events":[]}}'
            ;;
    esac
else
    echo '{{}}'
fi
exit 0
"""
    fake.write_text(script)
    fake.chmod(0o755)
    return str(bindir)


def _gateway_was_called(log_file: str) -> bool:
    if not os.path.exists(log_file):
        return False
    with open(log_file) as f:
        content = f.read()
    return "audit" in content


def _write_reviews(repo: Path, tree: str, record: dict) -> None:
    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    reviews.write_text(json.dumps(record) + "\n")


# ---- 測試 ----

def test_complete_success_path(tmp_path):
    """1. 完整成功路徑：寫紀錄 → commit 成功（fixture gateway）。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    # 寫入 PASS 審查紀錄
    _write_reviews(repo, tree, {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl",
        "note": "test"
    })

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode == 0, f"Expected success. Got: {result.stderr!r}"
    assert _gateway_was_called(log_file), "Gateway should be called for success path"


def test_missing_review_record_refused(tmp_path):
    """2. 缺審查紀錄 → commit 被拒（純文字階段，不需 Gateway）。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    # 不建立 openclaw-reviews.jsonl（確保不存在）
    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    if reviews.exists():
        reviews.unlink()

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    combined = result.stderr + result.stdout
    assert "沒有授權此實作者提交的審查紀錄" in combined, \
        f"Expected review-record rejection. Got: {combined!r}"
    assert not _gateway_was_called(log_file), \
        "Gateway should not be called when review record missing"


def test_self_review_refused_two_layers(tmp_path):
    """3. 審查者=實作者 → 被拒（兩層：run 與 session）。"""
    # --- 層 1: 同一 run（自審，run 層）---
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    _write_reviews(repo, tree, {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_IMPL,   # 與 implementer 相同 → 自審
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:same",
        "implementer_session": "agent:main:subagent:same",
        "note": "test"
    })

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    combined = result.stderr + result.stdout
    assert "自審" in combined, \
        f"Expected self-review rejection (run layer). Got: {combined!r}"
    assert not _gateway_was_called(log_file), \
        "Gateway should not be called for self-review at run level"

    # --- 層 2: 不同 run，相同 session（session 層）---
    repo2_dir = tmp_path / "repo2"
    repo2_dir.mkdir(exist_ok=True)
    repo2 = _make_repo(repo2_dir)
    tree2 = _current_tree(repo2)

    log_file2 = str(tmp_path / "openclaw_calls2.log")
    fake_dir2 = _make_fake_openclaw(repo2_dir, log_file2)

    _write_reviews(repo2, tree2, {
        "tree": tree2,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:same-session",
        "implementer_session": "agent:main:subagent:same-session",
        "note": "test"
    })

    msg_file2 = _write_msg(repo2, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree2}

""")
    env2 = _base_env()
    env2["PATH"] = fake_dir2 + ":" + env2["PATH"]

    result2 = _run_commit_msg(msg_file2, repo2, env2)
    assert result2.returncode != 0
    combined2 = result2.stderr + result2.stdout
    assert "自審" in combined2 or "同 session" in combined2, \
        f"Expected self-review rejection (session layer). Got: {combined2!r}"
    assert not _gateway_was_called(log_file2), \
        "Gateway should not be called for self-review at session level"


def test_record_not_pass_refused(tmp_path):
    """4. 紀錄非 PASS → 被拒（純文字階段，不需 Gateway）。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    _write_reviews(repo, tree, {
        "tree": tree,
        "verdict": "FAIL",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl",
        "note": "test"
    })

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    combined = result.stderr + result.stdout
    assert "最新審查結果是" in combined or \
           "沒有授權此實作者提交的審查紀錄" in combined, \
        f"Expected non-PASS rejection. Got: {combined!r}"
    assert not _gateway_was_called(log_file), \
        "Gateway should not be called when record is not PASS"


def test_delegated_by_run_missing_at_gateway(tmp_path):
    """5. Delegated-By 的 run 不存在 → 被拒（Gateway 階段）。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    # Delegated-By run 不存在 → fake openclaw 回空 events
    fake_dir = _make_fake_openclaw(tmp_path, log_file, impl_ok=False)

    # 寫入 PASS 紀錄，implementer_run 與 Delegated-By 一致（但該 run 不存在）
    _write_reviews(repo, tree, {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": RUN_ID_MISSING,
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl-missing",
        "note": "test"
    })

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_MISSING}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    combined = result.stderr + result.stdout
    # 應在 Gateway 階段失敗（run 不存在或未成功結束）
    assert "不是 Gateway 記錄中已成功結束的 subagent run" in combined or \
           "不存在於 Gateway 記錄" in combined, \
        f"Expected gateway-stage failure. Got: {combined!r}"
    assert _gateway_was_called(log_file), \
        "Gateway should be called when all text checks pass"


def test_no_gateway_pure_text_stage_rejections(tmp_path):
    """6. 無 Gateway 環境下，前五項的拒絕訊息皆為純文字階段訊息。

    PATH 裡沒有 openclaw，每種拒絕都應在純檢查階段失敗，
    訊息不能是「找不到 openclaw」。
    """
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    env = _base_env()  # PATH 不含 openclaw

    cases = [
        ("缺 Delegated-By", "just a commit message\n",
         "需要且只能有一個 Delegated-By trailer"),
        ("Delegated-By 格式錯誤",
         """bad commit

Delegated-By: not-a-uuid
""",
         "Delegated-By 格式錯誤"),
        ("缺 Reviewed-Tree",
         f"""commit message

Delegated-By: {RUN_ID_IMPL}
""",
         "需要且只能有一個 Reviewed-Tree trailer"),
        ("tree 不符（Reviewed-Tree 錯誤）",
         f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {"0" * 40}

""",
         "Reviewed-Tree="),
        ("缺審查紀錄",
         f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""",
         "沒有授權此實作者提交的審查紀錄"),
    ]

    for name, msg_content, expected_substring in cases:
        msg_file = _write_msg(repo, msg_content)
        result = _run_commit_msg(msg_file, repo, env)
        assert result.returncode != 0, f"{name}: 應被拒絕"
        combined = result.stderr + result.stdout
        assert expected_substring in combined, \
            f"{name}: 期望包含 {expected_substring!r}，實際: {combined!r}"
        assert "找不到 openclaw" not in combined, \
            f"{name}: 不應出現「找不到 openclaw」：{combined!r}"
