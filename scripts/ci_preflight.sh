#!/bin/sh
# Catch "passes here, fails on the Linux runner" before pushing.
#
# Six consecutive CI runs failed on environment gaps this script exists to
# name in a second:
#   1. ffmpeg / yt-dlp missing from the runner
#   2. pdftotext missing
#   3. `say` is macOS-only
#   4. `say` reached through a helper, invisible to a per-test scan
#   5. the integration marker never selected itself out of the run
#   6. /opt/homebrew/bin/opencc hardcoded as a fallback
#
# Two scans, both deliberately blunt. A blunt scan that fires on a real problem
# beats a clever one that stays quiet; the fix for a false positive is a
# one-line comment in PATH_OK_LINES below, not more logic here.
set -e
cd "$(git rev-parse --show-toplevel)"
python3 - <<'PY'
import ast, pathlib, re, subprocess, sys

MACOS_ONLY = {"say", "open", "pbcopy", "pbpaste", "osascript", "mdfind"}
SKIP_MARKS = {"local_env", "integration"}

# Files whose job is to name machine paths. Adding to this list is a deliberate
# act; it is not inferred from comments.
PATH_OK_FILES = set()

# Individual paths that must stay, with the reason. Keep this short.
PATH_OK_LINES = {
    # local_guard.py: the allowlists ARE path literals -- that is their job.
    # Rationale for the default lives in cli.py's output_dir assignment
    # (Deriving it from the allowlist keeps a bare `youtube-summary <url>` from
    # being rejected when `enforce_local_only` runs later in main()).
    ("local_guard.py", "/Volumes/Mini_4TB/ai_workspace"),
    ("local_guard.py", "/opt/homebrew/bin/yt-dlp"),
    ("local_guard.py", "/opt/homebrew/bin/ffmpeg"),
    ("local_guard.py", "/opt/homebrew/bin/mlx-whisper-cli"),
    # /usr/bin/say is the macOS built-in TTS voice (Meijia). It ships with every
    # macOS install, so this literal is portable -- a deliberate default, not a
    # leaked machine path.
    ("local_guard.py", "/usr/bin/say"),
    # vtt.py: opencc lookup chain -- PATH, then install prefixes, then Homebrew.
    ("vtt.py", "/opt/homebrew/bin:/usr/local/bin:/usr/bin"),
    ("vtt.py", "/opt"),
}

problems = []


# ── scan 1: macOS-only programs ──────────────────────────────────────────
def commands_run(node):
    out = set()
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Call):
            continue
        for a in sub.args:
            if isinstance(a, ast.List) and a.elts:
                e = a.elts[0]
                if isinstance(e, ast.Constant) and isinstance(e.value, str):
                    out.add(e.value)
            elif isinstance(a, ast.Constant) and isinstance(a.value, str):
                first = a.value.split()
                if first:
                    out.add(first[0])
    return out


def called_names(node):
    return {c.func.id for c in ast.walk(node)
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}


def marks_of(node):
    return {d.attr for d in node.decorator_list
            if isinstance(d, ast.Attribute) and d.attr in SKIP_MARKS}


for path in sorted(pathlib.Path("tests").glob("*.py")):
    if path.name == "hostile_check.py":
        continue
    try:
        tree = ast.parse(path.read_text())
    except SyntaxError:
        continue
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

    def reaches(name, seen=None):
        seen = seen or set()
        if name in seen or name not in funcs:
            return set()
        seen.add(name)
        node = funcs[name]
        found = commands_run(node) & MACOS_ONLY
        for callee in called_names(node):
            found |= reaches(callee, seen)
        return found

    for name, node in funcs.items():
        if not name.startswith("test_") or marks_of(node):
            continue
        hit = reaches(name)
        if hit:
            problems.append(
                f"  {path.name}:{node.lineno}  {name} reaches {sorted(hit)} "
                f"with no local_env marker"
            )


# ── scan 2: absolute paths in src/ ───────────────────────────────────────
# 覆蓋所有會被寫死的系統路徑前綴，並同時接受單引號與雙引號。
# 2026-11-30：原本只有 opt|usr/local|Users|home|Volumes|private 且只認雙引號，
# 導致 /usr/bin/NEW 與 '單引號' 都漏網（盲審 M6、M7 實證）。
ABS = re.compile(
    r"[/\\]?['\"](/(?:opt|usr/local|usr/bin|usr/sbin|bin|sbin|System|Library|"
    r"Applications|Users|home|Volumes|private|var|etc)/[^'\"\s]*)[\"']"
)

for py in sorted(pathlib.Path("src").rglob("*.py")):
    if py.name in PATH_OK_FILES:
        continue
    for i, line in enumerate(py.read_text().splitlines(), 1):
        if line.strip().startswith("#"):
            continue
        for m in ABS.finditer(line):
            if (py.name, m.group(1)) in PATH_OK_LINES:
                continue
            problems.append(
                f"  src/{py.name}:{i}  hardcodes {m.group(1)}"
                f"  -- derive it, or add it to PATH_OK_LINES with a reason"
            )


# ── 選擇器判決：驗「目的」，不是「字串」────────────────────────────
#
# 目的：CI 跑 pytest 時，帶 local_env 或 integration 標記的測試，
#       一個都不該被收進來。收進來就代表它們會在 runner 上執行。
#
# 錯誤做法（2026-11-30 盲審抓到的三個漏洞）：
#   1. 比對選擇器字串含不含 "local_env" / "integration"
#      -> `-m "local_env or integration"` 含這兩個字，卻把 12 個全收進來
#   2. 看 stdout 有沒有 "deselected"
#      -> `-m "not local_env or not integration"` 收 717 個、0 deselected，
#         只是巧合被「沒有排除任何測試」擋住
#
# 正確做法：把候選選擇器與「marked 測試」取交集，結果必須是 0 筆。
wf = pathlib.Path(".github/workflows/ci.yml")


def _find_pytest_python():
    """找一個真的能跑這個專案 pytest 的解釋器。

    不只檢查 `import pytest`：本機的系統 python3 有 pytest 但沒有
    pytest_socket，addopts 的 --disable-socket 會讓它直接 rc=4。
    所以用一次實際的 --collect-only 當作能力證明。
    """
    tried: list[str] = []

    # 候選順序：
    #   1. ./.venv          一般 clone
    #   2. <git common dir>/.venv   git worktree 沒有自己的 .venv，
    #                      但要跑同一份專案的測試，該用共用的那個。
    #                      worktree 的 --git-common-dir 指向主 repo 的 .git，
    #                      它的上層就是主 repo 根目錄。
    cands = [pathlib.Path(".venv/bin/python")]
    common = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        capture_output=True, text=True,
    )
    if common.returncode == 0 and common.stdout.strip():
        # --git-common-dir 可能回相對路徑（例如 ".git"），要對 cwd 解析
        common_dir = (pathlib.Path.cwd() / common.stdout.strip()).resolve()
        shared = common_dir.parent / ".venv" / "bin" / "python"
        if shared != cands[0]:
            cands.append(shared)
    cands.append(pathlib.Path(sys.executable))

    for cand in cands:
        if not cand.exists():
            tried.append(f"{cand}（不存在）")
            continue
        probe = subprocess.run(
            [str(cand), "-m", "pytest", "--collect-only", "-q",
             "-k", "__no_such_test__"],
            capture_output=True, text=True, timeout=120,
        )
        # rc=5 是「沒收集到測試」，正符合我們的 -k 條件 -> 解釋器可用
        if probe.returncode in (0, 5):
            return cand, ""
        # 只取「error」第一行會拿到 pytest 的 usage 橫幅，
        # 真正的原因（例如 unrecognized arguments: --disable-socket）在下一行。
        # 兩行都取，並優先選帶有具體參數名稱的那行。
        errs = [
            l.strip() for l in (probe.stderr or probe.stdout).splitlines()
            if "error" in l.lower() and l.strip()
        ]
        if not errs:
            # stderr 沒有 "error" 字樣時（例如 "No module named pytest"），
            # 只寫 rc=N 會把真因吞掉。取最後一行非空輸出。
            tail_lines = [
                l.strip() for l in (probe.stderr or probe.stdout).splitlines()
                if l.strip()
            ]
            detail = tail_lines[-1] if tail_lines else f"rc={probe.returncode}"
        elif len(errs) == 1:
            detail = errs[0]
        else:
            # 第二行通常才是真正的原因
            reason = next(
                (e for e in errs[1:] if "unrecognized" in e or "not found" in e),
                errs[1],
            )
            detail = reason
        tried.append(f"{cand}（{detail[:100]}）")
    return None, "; ".join(tried)


venv_py, why_not = _find_pytest_python()

if venv_py is None:
    problems.append(
        "  找不到能跑 pytest 的 Python，無法驗證 marker 選擇器\n"
        f"    試過：{why_not}\n"
        "    修法：python3 -m venv .venv && .venv/bin/pip install -e '.[test]'"
    )
elif not wf.exists():
    problems.append("  找不到 .github/workflows/ci.yml")
else:
    # 取 ci.yml 裡所有 pytest 的 -m 表達式，不是只取第一個。
    selectors: list[str] = []
    for line in wf.read_text().splitlines():
        if "pytest" not in line:
            continue
        m = re.search(r'-m\s+"([^"]+)"', line)
        if m:
            selectors.append(m.group(1))

    if not selectors:
        problems.append(
            "  .github/workflows/ci.yml 的 pytest 沒有 -m 選擇器"
            "  -- local_env / integration 測試會在 runner 上執行"
        )
    else:
        for selector in selectors:
            # 交集為 0 才算通過。這是唯一能同時抓到
            # 「漏掉某個 marker」與「選擇器寫反」的檢查。
            combined = f"(local_env or integration) and ({selector})"
            r = subprocess.run(
                [str(venv_py), "-m", "pytest", "--collect-only", "-q",
                 "-m", combined],
                capture_output=True, text=True, timeout=180,
            )

            text = (r.stdout or "") + "\n" + (r.stderr or "")

            # rc=5 是 pytest 的「沒有收集到任何測試」，正是我們要的結果。
            # 其他非零 rc 代表選擇器本身壞掉（語法錯、未註冊的 marker）。
            if r.returncode not in (0, 5):
                err_lines = [
                    l for l in text.splitlines()
                    if "ERROR" in l or "Unknown marker" in l
                ][:3]
                if not err_lines:
                    err_lines = text.splitlines()[-3:]
                problems.append(
                    f"  選擇器 -m \"{selector}\" 無法執行（rc={r.returncode}）：\n"
                    + "\n".join(f"    {l.strip()}" for l in err_lines)
                )
                continue

            leaked = [
                l.strip() for l in (r.stdout or "").splitlines()
                if l.strip().startswith("tests/")
            ]
            if leaked:
                shown = "\n".join(f"      {l}" for l in leaked[:5])
                more = f"\n      …另有 {len(leaked) - 5} 筆" if len(leaked) > 5 else ""
                problems.append(
                    f"  選擇器 -m \"{selector}\" 會把 {len(leaked)} 個 marked 測試"
                    f"收進 CI：\n{shown}{more}"
                )


if problems:
    print("CI WILL FAIL on these:")
    print("\n".join(problems))
    print("")
    print("怎麼修，看上面的訊息類型：")
    print("  - 'reaches <program>'         → 標 local_env，或裝那個程式")
    print("  - 'hardcodes <path>'          → 改成推導，或加進 PATH_OK_LINES 並寫理由")
    print("  - '選擇器 -m ... 會把 N 個'    → 改 ci.yml 的 -m 表達式，讓 marked 測試不被收進來")
    print("  - '選擇器 ... 無法執行'        → 看它印的 ERROR 行；可能是 marker 沒註冊")
    sys.exit(1)

print("preflight: clean")
PY
