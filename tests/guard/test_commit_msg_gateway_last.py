"""S3 commit-msg Gateway 後置測試。

驗證原則：
1. 所有純文字檢查（Delegated-By 格式、Reviewed-Tree 比對、
   審查紀錄查詢、測試消失宣告）在任何 Gateway 呼叫之前執行。
2. 當純文字檢查失敗時，Gateway 必須從未被呼叫（連 openclaw 都不需要）。
3. Gateway 只在所有純檢查通過後才被呼叫。
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

# tests/guard/test_commit_msg_gateway_last.py
#   → parents[1] = tests/  → parents[2] = repo root (yt_summary)
REPO = Path(__file__).resolve().parents[2]
COMMIT_MSG = str(REPO / "scripts/hooks/commit-msg")

RUN_ID_IMPL = "11111111-2222-3333-4444-555555555555"
RUN_ID_REV = "66666666-7777-8888-9999-aaaaaaaaaaaa"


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


def _make_fake_openclaw(tmp_path: Path, log_file: str) -> str:
    """建立會記錄呼叫的 fake openclaw，回傳其目錄路徑。

    對已知 run_id 回傳 finished+succeeded，其餘回傳空 events。
    """
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    fake = bindir / "openclaw"
    script = f"""#!/bin/sh
echo "$@" >> {log_file}
if echo "$@" | grep -q -- "--run"; then
    case "$@" in
        *{RUN_ID_IMPL}*)
            echo '{{"events":[{{"action":"agent.run.finished","status":"succeeded","sessionKey":"agent:main:subagent:xyz","runId":"{RUN_ID_IMPL}"}}]}}'
            ;;
        *{RUN_ID_REV}*)
            echo '{{"events":[{{"action":"agent.run.finished","status":"succeeded","sessionKey":"agent:main:subagent:abc","runId":"{RUN_ID_REV}"}}]}}'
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


# ---- 測試 ----

def test_text_checks_run_without_gateway(tmp_path):
    """純文字檢查失敗時，Gateway 必須從未被呼叫（連 openclaw 都不需要）。"""
    repo = _make_repo(tmp_path)

    # 訊息沒有 Delegated-By → 應在純格式檢查階段失敗
    msg_file = _write_msg(repo, "just a commit message\n")
    env = _base_env()  # PATH 不含 openclaw

    result = _run_commit_msg(msg_file, repo, env)

    assert result.returncode != 0
    stderr = result.stderr
    # 應該是純文字錯誤，不是 "找不到 openclaw"
    assert "需要且只能有一個 Delegated-By trailer" in stderr
    assert "找不到 openclaw" not in stderr
    assert not (repo / ".git" / "openclaw-commit-in-progress").exists()


def test_gateway_called_only_after_text_checks_pass(tmp_path):
    """當純文字檢查失敗時，Gateway 不得被呼叫；全部通過後才會呼叫。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    # Case 1: Delegated-By 格式錯誤 → 應在純檢查階段失敗，Gateway 未呼叫
    # （需空行才能被 git interpret-trailers 識別為 trailer）
    msg_file = _write_msg(repo, "bad commit\n\nDelegated-By: not-a-uuid\n")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    assert "Delegated-By 格式錯誤" in result.stderr

    # Gateway 應從未被呼叫
    assert not _gateway_was_called(log_file), \
        f"Gateway should not be called when text check fails. Log: {open(log_file).read() if os.path.exists(log_file) else '(no log)'}"

    # Case 2: 全部純檢查通過，Gateway 應被呼叫
    # 建立審查紀錄 jsonl（讓 check_review_record 通過）
    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    record = {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl",
        "note": "test"
    }
    reviews.write_text(json.dumps(record) + "\n")

    # 不加 Removes-Test：git interpret-trailers --parse 在有多種 trailer 時
    # 不會回傳全部；check_test_removal 在無測試變更時會自行通過。
    msg = f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

"""
    msg_file = _write_msg(repo, msg)

    # 清空 log
    if os.path.exists(log_file):
        os.remove(log_file)

    result = _run_commit_msg(msg_file, repo, env)
    # 不管最終 rc，Gateway 應已被呼叫（純檢查都通過了）
    assert _gateway_was_called(log_file), \
        f"Gateway should be called after all text checks pass. Log: {open(log_file).read() if os.path.exists(log_file) else '(no log)'}"


def test_missing_reviewed_tree_fails_before_gateway(tmp_path):
    """缺少 Reviewed-Tree → 在 Gateway 呼叫之前失敗。"""
    repo = _make_repo(tmp_path)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    assert "需要且只能有一個 Reviewed-Tree trailer" in result.stderr

    # Gateway 未被呼叫
    assert not _gateway_was_called(log_file), \
        f"Gateway should not be called when Reviewed-Tree missing. Log: {open(log_file).read() if os.path.exists(log_file) else '(no log)'}"


def test_bad_tree_fails_before_gateway(tmp_path):
    """Reviewed-Tree 與實際 tree 不符 → 在 Gateway 呼叫之前失敗。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    bad_tree = "0" * 40
    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {bad_tree}
""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    assert "Reviewed-Tree=" in result.stderr and "不符" in result.stderr
    assert "審查後內容被改過" in result.stderr

    # Gateway 未被呼叫
    assert not _gateway_was_called(log_file), \
        f"Gateway should not be called when tree mismatches. Log: {open(log_file).read() if os.path.exists(log_file) else '(no log)'}"


def test_unknown_run_fails_at_gateway_stage(tmp_path):
    """Delegated-By run 不明 → Gateway 被呼叫後在 gateway 階段失敗。"""
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    unknown_run = "00000000-0000-4000-8000-000000000001"

    # 建立審查紀錄（讓 check_review_record 通過，implementer_run 與 Delegated-By 一致）
    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    record = {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": unknown_run,  # 與 Delegated-By 一致
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl2",
        "note": "test"
    }
    reviews.write_text(json.dumps(record) + "\n")

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {unknown_run}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    # 應在 Gateway 階段失敗（run 不存在或未成功結束）
    combined = result.stderr + result.stdout
    assert "不是 Gateway 記錄中已成功結束的 subagent run" in combined or \
           "不存在於 Gateway 記錄" in combined, \
        f"Expected gateway-stage failure. Got: {combined}"

    # Gateway 應已被呼叫（純檢查都通過了，才會到這裡）
    assert _gateway_was_called(log_file), \
        f"Gateway should be called when all text checks pass. Log: {open(log_file).read() if os.path.exists(log_file) else '(no log)'}"


def test_missing_review_record_refused_before_gateway(tmp_path):
    """T1：缺審查紀錄 → 拒絕，且在 Gateway 呼叫之前失敗（守 M7）。

    移除 check_review_record.py 呼叫後，這一段不再有任何拒絕，
    25 個測試都會綠，沒有抗議。T1 直接驗證：
    - 無 openclaw-reviews.jsonl → commit 必須失敗
    - stderr 包含「沒有授權此實作者提交的審查紀錄」
    - Gateway 從未被呼叫（check_review_record 在 verify_run 之前）
    """
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    # 不建立 openclaw-reviews.jsonl → 紀錄檔不存在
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

    # Gateway 從未被呼叫（純檢查階段就失敗了）
    assert not _gateway_was_called(log_file), \
        f"Gateway should not be called when review record missing. Log: {open(log_file).read() if os.path.exists(log_file) else '(no log)'}"


def test_review_record_not_pass_refused(tmp_path):
    """T2：最新紀錄不是 PASS → 拒絕（守 M7 的判定分支）。

    寫一筆同 tree、verdict=FAIL 的紀錄 → commit 必須失敗。
    移除 check_review_record.py 後，這一段不再有任何拒絕 → T2 紅。
    """
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    record = {
        "tree": tree,
        "verdict": "FAIL",
        "reviewer_run": RUN_ID_REV,
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:rev",
        "implementer_session": "agent:main:subagent:impl",
        "note": "test"
    }
    reviews.write_text(json.dumps(record) + "\n")

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    combined = result.stderr + result.stdout
    # check_review_record 輸出「最新審查結果是 FAIL」，commit-msg 包裝後
    # 還會加上「沒有授權此實作者提交的審查紀錄」
    assert "最新審查結果是" in combined or \
           "沒有授權此實作者提交的審查紀錄" in combined, \
        f"Expected non-PASS rejection. Got: {combined!r}"


def test_self_review_refused(tmp_path):
    """T3：審查者 = 實作者 → 拒絕（守 M7 的自審分支）。

    寫一筆同 tree、PASS，但 reviewer_run == implementer_run 的紀錄
    → commit 必須失敗，stderr 包含「自審」。
    移除 check_review_record.py 後，這一段不再有任何拒絕 → T3 紅。
    """
    repo = _make_repo(tmp_path)
    tree = _current_tree(repo)

    log_file = str(tmp_path / "openclaw_calls.log")
    fake_dir = _make_fake_openclaw(tmp_path, log_file)

    reviews = repo / ".git" / "openclaw-reviews.jsonl"
    record = {
        "tree": tree,
        "verdict": "PASS",
        "reviewer_run": RUN_ID_IMPL,   # 與 implementer 相同 → 自審
        "implementer_run": RUN_ID_IMPL,
        "reviewer_session": "agent:main:subagent:same",
        "implementer_session": "agent:main:subagent:same",
        "note": "test"
    }
    reviews.write_text(json.dumps(record) + "\n")

    msg_file = _write_msg(repo, f"""commit message

Delegated-By: {RUN_ID_IMPL}
Reviewed-Tree: {tree}

""")
    env = _base_env()
    env["PATH"] = fake_dir + ":" + env["PATH"]

    result = _run_commit_msg(msg_file, repo, env)
    assert result.returncode != 0
    combined = result.stderr + result.stdout
    # check_review_record 輸出「審查者與實作者是同一個 run（自審）」
    assert "自審" in combined, \
        f"Expected self-review rejection. Got: {combined!r}"
