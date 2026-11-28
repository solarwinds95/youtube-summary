#!/bin/sh
# Catch "passes here, fails on the Linux runner" before pushing.
#
# Four consecutive CI runs failed on environment gaps this script exists to
# name in one second:
#   1. ffmpeg / yt-dlp missing       -> apt-get in the workflow
#   2. pdftotext missing             -> poppler-utils
#   3. `say` in a test function      -> local_env marker
#   4. `say` inside a *helper* those tests call -> the first version of this
#      script missed it, because it only looked at each test's own body.
#
# So: build the call graph. A test is unsafe if it reaches a macOS-only
# program directly OR through any module-level helper it calls.
set -e
cd "$(git rev-parse --show-toplevel)"
python3 - <<'PY'
import ast, pathlib, sys

MACOS_ONLY = {"say", "open", "pbcopy", "pbpaste", "osascript", "mdfind"}
SKIP_MARKS = {"local_env", "integration"}


def commands_run(node):
    """String literals that look like the first element of a subprocess argv."""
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
    out = set()
    for d in node.decorator_list:
        if isinstance(d, ast.Attribute) and d.attr in SKIP_MARKS:
            out.add(d.attr)
    return out


problems = []
for path in sorted(pathlib.Path("tests").glob("*.py")):
    if path.name == "hostile_check.py":
        continue
    try:
        tree = ast.parse(path.read_text())
    except SyntaxError:
        continue

    funcs = {n.name: n for n in ast.walk(tree)
             if isinstance(n, ast.FunctionDef)}

    def reaches_macos(name, seen=None):
        """Does this function run a macOS-only program, directly or via calls?"""
        seen = seen or set()
        if name in seen or name not in funcs:
            return set()
        seen.add(name)
        node = funcs[name]
        direct = commands_run(node) & MACOS_ONLY
        indirect = set()
        for callee in called_names(node):
            indirect |= reaches_macos(callee, seen)
        return direct | indirect

    for name, node in funcs.items():
        if not name.startswith("test_"):
            continue
        hit = reaches_macos(name)
        if not hit:
            continue
        if marks_of(node):
            continue          # deliberately skipped in CI
        problems.append(
            f"  {path.name}:{node.lineno}  {name} reaches {sorted(hit)} "
            f"(directly or through a helper) with no local_env marker"
        )

# The integration marker only skips when the run selects it. A CI command that
# omits `-m "not integration"` will execute every integration test, and those
# reach the network and macOS tools. Check the workflow says so.
wf = pathlib.Path(".github/workflows/ci.yml")
if wf.exists():
    text = wf.read_text()
    for line in text.splitlines():
        if "pytest" in line and "run:" in line:
            if "not integration" not in line:
                problems.append(
                    f"  .github/workflows/ci.yml: CI runs `{line.strip()}` "
                    f"without excluding integration tests"
                )

# Absolute paths that leak this machine into the code. A hardcoded
# /opt/homebrew or /Volumes path is invisible until a different machine runs
# it -- one of the six red CI runs was exactly this (_OPENCC_BIN fell back to
# /opt/homebrew/bin/opencc).
#
# Allowed without justification, because the path IS the behaviour:
#   local_guard.py  -- the allowlist is by definition machine-specific
#   tests/*         -- a test may assert against this machine (mark local_env)
# Everything in src/ needs scrubbing or, if it must stay, a comment saying why.
ALLOWED_PATH_FILES = {"local_guard.py"}
import re as _re
ABS = _re.compile(r'"(/(?:opt|usr/local|Users|home|Volumes|private)/[^"]*)"')

for py in sorted(pathlib.Path("src").rglob("*.py")):
    if py.name in ALLOWED_PATH_FILES:
        continue
    for i, line in enumerate(py.read_text().splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        m = ABS.search(line)
        if not m:
            continue
        # A fallback after shutil.which(...) is defensible; still name it.
        if "shutil.which" in line or "which(" in line:
            continue
        problems.append(
            f"  src/{py.name}:{i}  hardcodes {m.group(1)}"
            f"  (machine-specific; derive it or document why)"
        )

if problems:
    print("CI WILL FAIL on these (programs absent from ubuntu-latest):")
    print("\n".join(problems))
    print("")
    print("Mark those tests @pytest.mark.local_env, or install the program")
    print("in .github/workflows/ci.yml.")
    sys.exit(1)

print("preflight: every test reaching a macOS-only program is marked")
PY
