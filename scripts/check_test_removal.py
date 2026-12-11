#!/usr/bin/env python3
"""check_test_removal v3 (H21). 比對兩個狀態之間 tests/test_*.py 的測試 ID（路徑::名稱）。

路徑一律以 -z 取得：非 ASCII 檔名不會被 git 加引號而漏檢（H20 v2 的缺陷）。

用法（三選一）：
  check_test_removal.py <COMMIT_EDITMSG>
      commit-msg（一般 commit）：HEAD → 索引。重複 def 報錯；消失的測試必須在訊息中以
      `Removes-Test: <path>::<name>` 逐條宣告，宣告必須恰好等於消失集合。
  check_test_removal.py --amend <msgfile> <rev>
      commit-msg（amend 改寫訊息）與 ref-transaction（amend 放行）：<rev>^ → <rev>，
      宣告取自 <msgfile>（ref-transaction 會先把 `git cat-file commit <rev>` 寫入該檔）。
  check_test_removal.py --precommit
      pre-commit：HEAD → 索引。只報重複 def；消失的測試只列出（pre-commit 執行時還沒有
      commit message，宣告由 commit-msg 檢查）。

已知限制：只看模組頂層的 def 與 Test* 類別內的 def；被 if/try 包住的 def 不計。
退出碼：0 通過；1 有錯；2 用法錯誤；git 失敗時 fail-closed 結束。
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys

TEST_FILE = re.compile(r"(^|/)test_[^/]*\.py$")
DECL = re.compile(r"^Removes-Test:[ \t]*(\S+)[ \t]*$", re.MULTILINE)
USAGE = ("usage: check_test_removal.py <COMMIT_EDITMSG> | "
         "--amend <msgfile> <rev> | --precommit")


def git_bytes(*args: str) -> bytes:
    r = subprocess.run(["git", *args], check=False, capture_output=True)
    if r.returncode != 0:
        msg = r.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"🛑 git {' '.join(args)} 失敗（fail-closed）：{msg}")
    return r.stdout


def rev_exists(rev: str) -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", rev],
                          check=False, capture_output=True).returncode == 0


def test_paths(rev: str) -> list[str]:
    if rev == ":":
        raw = git_bytes("ls-files", "-z", "--", "tests")
    else:
        raw = git_bytes("ls-tree", "-r", "-z", "--name-only", rev, "--", "tests")
    return [p for p in raw.decode("utf-8").split("\0") if p and TEST_FILE.search(p)]


def source(rev: str, path: str) -> str:
    spec = f":{path}" if rev == ":" else f"{rev}:{path}"
    return git_bytes("show", spec).decode("utf-8")


def names(src: str) -> list[str]:
    out: list[str] = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            out.append(node.name)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            out += [f"{node.name}::{s.name}" for s in node.body
                    if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and s.name.startswith("test_")]
    return out


def collect(rev: str, report_dups: bool) -> tuple[set[str], list[str]]:
    found: set[str] = set()
    errs: list[str] = []
    if rev != ":" and not rev_exists(rev):
        return found, errs            # 沒有 HEAD（unborn）或沒有父 commit：基準為空
    for path in test_paths(rev):
        try:
            ns = names(source(rev, path))
        except SyntaxError as e:
            errs.append(f"語法錯誤（fail-closed，無法計數）：{path}:{e.lineno}")
            continue
        if report_dups:
            for d in sorted({n for n in ns if ns.count(n) > 1}):
                errs.append(f"同名 def 重複（後者覆蓋前者，前者靜默失效）：{path}::{d}")
        found |= {f"{path}::{n}" for n in ns}
    return found, errs


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args == ["--precommit"]:
        base_rev, head_rev, msg_path = "HEAD", ":", None
    elif len(args) == 1 and not args[0].startswith("-"):
        base_rev, head_rev, msg_path = "HEAD", ":", args[0]
    elif len(args) == 3 and args[0] == "--amend":
        msg_path, rev = args[1], args[2]
        base_rev, head_rev = f"{rev}^", rev
    else:
        print(USAGE, file=sys.stderr)
        return 2

    declared = None
    if msg_path is not None:
        with open(msg_path, encoding="utf-8") as f:
            declared = set(DECL.findall(f.read()))

    base_ids, base_errs = collect(base_rev, report_dups=False)
    head_ids, head_errs = collect(head_rev, report_dups=True)
    missing = base_ids - head_ids
    errs = base_errs + head_errs

    if declared is None:                          # --precommit
        for e in errs:
            print("🛑 " + e, file=sys.stderr)
        if missing:
            print("ℹ 本次消失的測試（commit-msg 會要求 Removes-Test 逐條宣告）：", file=sys.stderr)
            for m in sorted(missing):
                print(f"   - {m}", file=sys.stderr)
        return 1 if errs else 0

    errs += [f"消失未宣告：{m}" for m in sorted(missing - declared)]
    errs += [f"過期宣告（實際未消失）：{s}" for s in sorted(declared - missing)]
    for e in errs:
        print("🛑 " + e, file=sys.stderr)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
