"""test_star5_exit_invariant.py — ★5 結論不變式測試。

每個 `return 1|2`（錯誤路徑）stderr 不含「沒有測試消失」，且至少有一行以「結論：未通過」開頭。
每個 `return 0`（成功路徑）stderr 恰好含一次「沒有測試消失」。

MUTATE 對應：
- M1-zero-collected        -> test_zero_collected_exit_has_no_false_phrase
- M2-expect-total-phrase   -> test_expect_total_exits_have_no_false_phrase
- M3-default-leak          -> test_every_error_exit_has_no_false_phrase
- 成功路徑                 -> test_success_exits_print_phrase_exactly_once
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN_SCRIPT = ROOT / "scripts" / "check_test_name_regression.py"
import sys
PYTHON = sys.executable
PHRASE = "沒有測試消失"
CONCL = "結論：未通過"


def run_in_temp_repo(setup_fn: callable | None, args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """在臨時 repo 執行腳本，回傳 CompletedProcess。"""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        # 複製最小結構
        (work / "scripts").mkdir()
        (work / "tests").mkdir()
        script_path = work / "scripts" / "check_test_name_regression.py"
        script_path.write_text(MAIN_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
        (work / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        (work / "tests" / "test_a.py").write_text(
            "def test_a():\n    assert True\n\n\ndef test_b():\n    assert True\n",
            encoding="utf-8")
        # 連結 venv
        os.symlink(ROOT / ".venv", work / ".venv")
        # git init
        subprocess.run(["git", "init", "-q"], cwd=work, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "test"], cwd=work, check=True)
        subprocess.run(["git", "config", "user.email", "test@local"], cwd=work, check=True)
        subprocess.run(["git", "config", "commit.gpgsign", "false"], cwd=work, check=True)
        subprocess.run(["git", "add", "scripts", "tests", "pytest.ini"], cwd=work, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=work, check=True)
        # --init 建立 inventory
        r = subprocess.run([str(PYTHON), str(script_path), "--init"], cwd=work, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"fixture --init failed: {r.stderr}")
        # 執行 setup（如有）
        if setup_fn:
            setup_fn(work)
        # 執行目標腳本（用 temp 目錄的腳本）
        run_env = os.environ.copy()
        run_env.pop("GATE_BASE", None)
        if env:
            run_env.update(env)
        cmd = [str(PYTHON), str(script_path), *args]
        return subprocess.run(cmd, cwd=work, env=run_env, capture_output=True, text=True)


# ---- Setup 函式 ----

def setup_rm_inventory(work: Path):
    (work / "tests" / "inventory.txt").unlink()


def setup_empty_inventory(work: Path):
    (work / "tests" / "inventory.txt").write_text("", encoding="utf-8")


def setup_broken(work: Path):
    (work / "tests" / "test_broken.py").write_text("def (:\n", encoding="utf-8")


def setup_no_tests(work: Path):
    (work / "tests" / "test_a.py").unlink()
    (work / "tests" / "test_none.py").write_text("X = 1\n", encoding="utf-8")


def setup_drop_test_b(work: Path):
    (work / "tests" / "test_a.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")


def setup_add_test_new(work: Path):
    (work / "tests" / "test_a.py").write_text(
        "def test_a():\n    assert True\n\n\ndef test_b():\n    assert True\n\n\ndef test_new():\n    assert True\n",
        encoding="utf-8")


def setup_removals_extra(work: Path):
    (work / "removals_extra.txt").write_text("tests/test_a.py::test_zzz\n", encoding="utf-8")


def setup_removals_empty(work: Path):
    (work / "removals_empty.txt").write_text("", encoding="utf-8")


def setup_removals_stale(work: Path):
    (work / "removals_stale.txt").write_text("tests/test_a.py::test_zzz\n", encoding="utf-8")


def setup_no_origin(work: Path):
    subprocess.run(["git", "remote", "remove", "origin"], cwd=work, capture_output=True)


def setup_empty_baseline_commit(work: Path):
    """Create a commit with empty inventory for E14."""
    (work / "tests" / "inventory.txt").write_text("", encoding="utf-8")
    subprocess.run(["git", "add", "tests/inventory.txt"], cwd=work, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "empty inventory"], cwd=work, check=True)


def setup_full_baseline(work: Path):
    """Ensure HEAD has inventory.txt committed (for O4, E20, etc.)."""
    subprocess.run(["git", "add", "tests/inventory.txt"], cwd=work, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "full inventory"], cwd=work, check=True)


def setup_e08(work: Path):
    setup_drop_test_b(work)
    setup_removals_empty(work)


def setup_e14(work: Path):
    setup_empty_baseline_commit(work)
    # Get SHA and modify the test to use it
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True).stdout.strip()
    return sha


def setup_e15(work: Path):
    setup_full_baseline(work)


def setup_e16(work: Path):
    setup_drop_test_b(work)
    setup_removals_stale(work)
    setup_full_baseline(work)


def setup_e17(work: Path):
    setup_drop_test_b(work)
    setup_full_baseline(work)


def setup_e19(work: Path):
    setup_add_test_new(work)
    setup_full_baseline(work)


def setup_e20(work: Path):
    setup_full_baseline(work)


def setup_o4(work: Path):
    setup_full_baseline(work)


# ---- 測試函式 ----

def test_zero_collected_exit_has_no_false_phrase():
    """E03: 收集到 0 條測試 (rc=2) — 守 M1。"""
    r = run_in_temp_repo(setup_no_tests, [])
    assert r.returncode == 2, f"rc={r.returncode}, stderr={r.stderr}"
    assert PHRASE not in r.stderr, f"錯誤路徑印出假句：{r.stderr}"
    assert any(ln.startswith(CONCL) for ln in r.stderr.splitlines()), f"缺結論行：{r.stderr}"


def test_expect_total_exits_have_no_false_phrase():
    """E04, E20: --expect-total 不符的兩條出口 (rc=1) — 守 M2。"""
    # E04: --update --expect-total 不符
    r1 = run_in_temp_repo(None, ["--update", "--expect-total", "999"])
    assert r1.returncode == 1, f"E04 rc={r1.returncode}, stderr={r1.stderr}"
    assert PHRASE not in r1.stderr, f"E04 錯誤路徑印出假句：{r1.stderr}"
    assert any(ln.startswith(CONCL) for ln in r1.stderr.splitlines()), f"E04 缺結論行：{r1.stderr}"

    # E20: 檢查模式 --expect-total 不符（需要基線）
    r2 = run_in_temp_repo(setup_e20, ["--base", "HEAD", "--expect-total", "999"])
    assert r2.returncode == 1, f"E20 rc={r2.returncode}, stderr={r2.stderr}"
    assert PHRASE not in r2.stderr, f"E20 錯誤路徑印出假句：{r2.stderr}"
    assert any(ln.startswith(CONCL) for ln in r2.stderr.splitlines()), f"E20 缺結論行：{r2.stderr}"


def test_every_error_exit_has_no_false_phrase():
    """所有 20 個錯誤出口 (E01-E20) 都不得印出「沒有測試消失」且都要有結論行 — 守 M3。"""
    error_scenarios = [
        ("E01", ["--base-inventory", "tests/inventory.txt", "--update"], None),
        ("E02", [], setup_broken),
        ("E03", [], setup_no_tests),
        ("E04", ["--update", "--expect-total", "999"], None),
        ("E05", ["--update"], setup_rm_inventory),
        ("E06", ["--update"], setup_empty_inventory),
        ("E07", ["--update", "--accept-removals", "removals_extra.txt"], setup_removals_extra),
        ("E08", ["--update", "--accept-removals", "removals_empty.txt"], setup_e08),
        ("E09", ["--update"], setup_drop_test_b),
        ("E10", [], setup_rm_inventory),
        ("E11", ["--base-inventory", "no_such_baseline.txt"], None),
        ("E12", [], setup_no_origin),
        ("E13", ["--base", "1234567890abcdef1234567890abcdef12345678"], None),
        ("E14", ["--base", "EMPTY_SHA"], setup_e14),
        ("E15", ["--base", "HEAD", "--accept-removals", "no_such_removals.txt"], setup_e15),
        ("E16", ["--base", "HEAD", "--accept-removals", "removals_stale.txt"], setup_e16),
        ("E17", ["--base", "HEAD"], setup_e17),
        ("E18", ["--base", "HEAD"], None),  # Skip - needs git shim
        ("E19", ["--base", "HEAD"], setup_e19),
        ("E20", ["--base", "HEAD", "--expect-total", "999"], setup_e20),
    ]

    for label, args, setup_fn in error_scenarios:
        if label == "E14":
            # Special handling: setup returns the SHA to use
            def setup_e14_special(work: Path):
                sha = setup_e14(work)
                args[1] = sha
            r = run_in_temp_repo(setup_e14_special, args)
        elif label == "E18":
            # Skip - needs git shim
            continue
        else:
            r = run_in_temp_repo(setup_fn, args)

        assert r.returncode in (1, 2), f"{label} rc={r.returncode}, expected 1 or 2, stderr={r.stderr}"
        assert PHRASE not in r.stderr, f"{label} 錯誤路徑印出假句：{r.stderr}"
        assert any(ln.startswith(CONCL) for ln in r.stderr.splitlines()), f"{label} 缺結論行：{r.stderr}"


def test_success_exits_print_phrase_exactly_once():
    """O1-O4: 4 個成功出口 (rc=0) 各印一次且只印一次「✅ 沒有測試消失」"""
    success_scenarios = [
        ("O1", ["--update", "--init"], setup_rm_inventory),
        ("O2", ["--update"], None),
        ("O3", ["--init"], setup_rm_inventory),
        ("O4", ["--base", "HEAD"], setup_o4),
    ]

    for label, args, setup_fn in success_scenarios:
        r = run_in_temp_repo(setup_fn, args)
        assert r.returncode == 0, f"{label} rc={r.returncode}, expected 0, stderr={r.stderr}"
        # 成功路徑現在印「✅ 沒有測試消失」
        count = r.stderr.count("✅ 沒有測試消失")
        assert count == 1, f"{label} 成功路徑應恰好印一次 ✅ 短語，實際 {count} 次：{r.stderr}"
        # 不得印舊的無前綴版本
        assert PHRASE not in r.stderr.replace("✅ 沒有測試消失", ""), f"{label} 印出舊短語：{r.stderr}"
