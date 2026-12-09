#!/usr/bin/env python3
"""檢查測試檔裡有沒有「假測試」——以測試名存在性為中心。

判準：
  1. 測試名存在性：AST 宣告的 test_* 名必須出現在 pytest --collect-only 的
     node id 清單中。宣告但未收集 → 報「宣告但未收集」。
  2. 空殼：扣掉 docstring / Pass / ...（Expr Constant）後 body 沒實質語句 →
     報「空殼」。opt-out: @pytest.mark.usefixtures / module-level
     pytestmark usefixtures / @pytest.mark.skip / skipif。
  3. 死碼：body 直接層級出現 Return/Raise/pytest.skip/fail/xfail 之後仍有
     語句 → 報「死碼」。
  4. async：AsyncFunctionDef 與 FunctionDef 一視同仁。

G-1: 收集失敗（非零退出）必須印完整 stderr，並回傳非零。
G-2: 環境問題（找不到 pytest、路徑錯）不得靜默，與測試問題區分。
G-3: 輸出格式固定：
  檢查 N 個測試檔、M 條收集項
  發現 K 個問題：
    - <檔案>:<行>: <類別> — <說明>
  K=0 → ✅ 無假測試
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path


def _is_parametrize_call(dec: ast.AST) -> bool:
    if not isinstance(dec, ast.Call):
        return False
    func = dec.func
    name = ""
    if isinstance(func, ast.Attribute):
        name = func.attr
    elif isinstance(func, ast.Name):
        name = func.id
    else:
        try:
            name = ast.unparse(func)
        except Exception:
            name = ""
    return "parametrize" in name


def _argvalues_count(dec: ast.Call) -> int:
    if len(dec.args) > 1 and isinstance(
        dec.args[1], (ast.List, ast.Tuple, ast.Set)
    ):
        return len(dec.args[1].elts)
    for kw in dec.keywords:
        if kw.arg == "argvalues" and isinstance(
            kw.value, (ast.List, ast.Tuple, ast.Set)
        ):
            return len(kw.value.elts)
    return 1


def _expected_count(node) -> int:
    total = 1
    for dec in node.decorator_list:
        if _is_parametrize_call(dec):
            c = _argvalues_count(dec)
            if c:
                total *= c
    return total


def _dec_strings(node) -> list[str]:
    out = []
    for dec in node.decorator_list:
        try:
            out.append(ast.unparse(dec))
        except Exception:
            out.append("")
    return out


def _has_usefixtures(node) -> bool:
    for s in _dec_strings(node):
        if "usefixtures" in s:
            return True
    return False


def _module_usefixtures(tree) -> bool:
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "pytestmark":
                    try:
                        s = ast.unparse(stmt.value)
                    except Exception:
                        s = ""
                    if "usefixtures" in s:
                        return True
    return False


def _is_skip(node) -> bool:
    for s in _dec_strings(node):
        low = s.lower()
        if "skip" in low:
            return True
    return False


def _is_non_exec(stmt) -> bool:
    if isinstance(stmt, ast.Pass):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return True
    return False


def _is_empty_shell(body) -> bool:
    return all(_is_non_exec(st) for st in body)


def _terminator_index(body) -> int:
    """回傳第一個終止語句的索引，沒有則 -1。"""
    for i, st in enumerate(body):
        if isinstance(st, (ast.Return, ast.Raise)):
            return i
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
            func = st.value.func
            name = ""
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            else:
                try:
                    name = ast.unparse(func)
                except Exception:
                    name = ""
            if name in (
                "pytest.skip",
                "pytest.fail",
                "pytest.xfail",
                "skip",
                "fail",
                "xfail",
            ):
                return i
    return -1


def _has_dead_code(body) -> bool:
    idx = _terminator_index(body)
    if idx == -1:
        return False
    return len(body) > idx + 1


def collect_tests(root: Path):
    """跑 pytest --collect-only，回傳 (file->[nodeid], stdout, stderr, rc)。"""
    cmd = [sys.executable, "-m", "pytest", str(root), "--collect-only", "-q"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as e:
        return {}, "", f"找不到 pytest 執行檔：{e}", 127
    except OSError as e:
        return {}, "", f"無法啟動 pytest：{e}", 127

    by_file: dict[str, list[str]] = {}
    for line in proc.stdout.splitlines():
        if "::" not in line:
            continue
        file_part = line.split("::", 1)[0]
        by_file.setdefault(file_part, []).append(line)
    return by_file, proc.stdout, proc.stderr, proc.returncode


def _matches(node_id: str, name: str) -> bool:
    seg = node_id.rsplit("::", 1)[-1]
    return seg == name or seg.startswith(name + "[")


def _find_collected(p: Path, by_file: dict[str, list[str]]) -> list[str]:
    s = str(p)
    if s in by_file:
        return by_file[s]
    try:
        rel = str(p.relative_to(Path.cwd()))
        if rel in by_file:
            return by_file[rel]
    except ValueError:
        pass
    name = p.name
    for k, v in by_file.items():
        if k == name or k.endswith("/" + name):
            return v
    return []


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else "tests")
    if not root.exists():
        print(f"路徑不存在：{root}")
        return 2

    files = sorted(p for p in root.rglob("test_*.py") if p.is_file())
    if not files:
        print(f"沒有找到測試檔：{root}")
        return 1

    by_file, out, err, rc = collect_tests(root)
    if rc != 0:
        # G-1: 收集失敗必須印完整 stderr，並回傳非零
        if err:
            print(err, end="")
        if out:
            print(out, end="")
        return 1

    total_collected = sum(len(v) for v in by_file.values())
    problems: list[str] = []

    for p in files:
        src = p.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            problems.append(
                f"{p}:{e.lineno or 0}: 語法錯誤 — {e.msg}"
            )
            continue

        declared: list[tuple[str, int]] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test_"
            ):
                declared.append((node.name, node.lineno))

        module_opt = _module_usefixtures(tree)

        # 判準 2 與 3：逐函式
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not node.name.startswith("test_"):
                continue

            skip_opt = _is_skip(node) or _has_usefixtures(node)

            # 判準 2：空殼
            if not skip_opt and not module_opt:
                if _is_empty_shell(node.body):
                    problems.append(
                        f"{p}:{node.lineno}: 空殼 — {node.name} body 無實質語句"
                    )
                    continue

            # 判準 3：死碼（直接層級）
            if _has_dead_code(node.body):
                problems.append(
                    f"{p}:{node.lineno}: 死碼 — {node.name} 終止語句之後仍有語句"
                )

        # 判準 1：測試名存在性
        collected_ids = _find_collected(p, by_file)
        for name, lineno in declared:
            matching = [cid for cid in collected_ids if _matches(cid, name)]
            if not matching:
                problems.append(
                    f"{p}:{lineno}: 宣告但未收集 — {name}"
                )

    print(f"檢查 {len(files)} 個測試檔、{total_collected} 條收集項")
    if problems:
        print(f"發現 {len(problems)} 個問題：")
        for pr in problems:
            print("  -", pr)
        return 1
    print("✅ 無假測試")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
