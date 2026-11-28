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
# one-line comment in SKIP_PATHS below, not more logic here.
set -e
cd "$(git rev-parse --show-toplevel)"
python3 - <<'PY'
import ast, pathlib, re, sys

MACOS_ONLY = {"say", "open", "pbcopy", "pbpaste", "osascript", "mdfind"}
SKIP_MARKS = {"local_env", "integration"}

# Files whose job is to name machine paths. Adding to this list is a deliberate
# act; it is not inferred from comments.
PATH_OK_FILES = {"local_guard.py"}

# Individual paths that must stay, with the reason. Keep this short.
PATH_OK_LINES = {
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
ABS = re.compile(r'"(/(?:opt|usr/local|Users|home|Volumes|private)[^"]*)"')

for py in sorted(pathlib.Path("src").rglob("*.py")):
    if py.name in PATH_OK_FILES:
        continue
    for i, line in enumerate(py.read_text().splitlines(), 1):
        if line.strip().startswith("#"):
            continue
        m = ABS.search(line)
        if not m:
            continue
        if (py.name, m.group(1)) in PATH_OK_LINES:
            continue
        problems.append(
            f"  src/{py.name}:{i}  hardcodes {m.group(1)}"
            f"  -- derive it, or add it to PATH_OK_LINES with a reason"
        )


# ── the CI command must actually select the markers out ──────────────────
wf = pathlib.Path(".github/workflows/ci.yml")
if wf.exists():
    for line in wf.read_text().splitlines():
        if "pytest" in line and "run:" in line:
            if "not integration" not in line:
                problems.append(
                    f"  .github/workflows/ci.yml  runs `{line.strip()}` "
                    f"without excluding integration tests"
                )


if problems:
    print("CI WILL FAIL on these:")
    print("\n".join(problems))
    print("")
    print("Either mark the test, install the program, or add the path to")
    print("PATH_OK_LINES in this script with a one-line reason.")
    sys.exit(1)

print("preflight: clean")
PY
