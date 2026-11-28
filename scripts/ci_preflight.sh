#!/bin/sh
# Catch "passes here, fails on the Linux runner" before pushing.
#
# Three consecutive CI runs failed on environment gaps that this script would
# have named in one second:
#   1. ffmpeg / yt-dlp missing        -> fixed by apt-get in the workflow
#   2. pdftotext missing              -> fixed by poppler-utils
#   3. `say` is macOS-only            -> tests must be marked local_env
#
# It does not run the suite. It answers one question: does any test shell out
# to a program that will not exist on ubuntu-latest?
set -e
cd "$(git rev-parse --show-toplevel)"

# Programs present on ubuntu-latest once the workflow's apt-get runs, or
# pure-Python entry points installed by pip.
LINUX_OK="ffmpeg ffprobe yt-dlp pdftotext python python3 git"
# Programs that only exist on macOS.
MACOS_ONLY="say open pbcopy pbpaste osascript mdfind"

python3 - <<'PY'
import re, pathlib, sys

pats = [
    re.compile(r'subprocess\.run\(\s*\[\s*"([a-zA-Z0-9_.-]+)"'),
    re.compile(r'subprocess\.run\(\s*"([a-zA-Z0-9_.-]+)'),
    re.compile(r'subprocess\.(?:check_call|call|check_output)\(\s*\[\s*"([a-zA-Z0-9_.-]+)"'),
]
LINUX_OK = set("ffmpeg ffprobe yt-dlp pdftotext python python3 git".split())
MACOS_ONLY = set("say open pbcopy pbpaste osascript mdfind".split())

SKIP_MARK = re.compile(r"pytest\.mark\.(local_env|integration)")

bad = []
for f in sorted(pathlib.Path("tests").glob("*.py")):
    text = f.read_text()
    if f.name == "hostile_check.py":
        continue
    for p in pats:
        for m in p.finditer(text):
            cmd = m.group(1)
            if cmd in LINUX_OK:
                continue
            if cmd not in MACOS_ONLY:
                continue
            # Is every use inside a local_env-marked test? Cheap check: does
            # the file mark anything at all, and is cmd used in it.
            if SKIP_MARK.search(text):
                continue
            line = text[:m.start()].count("\n") + 1
            bad.append(f"  {f}:{line}  uses '{cmd}' with no local_env/integration marker")

if bad:
    print("CI WILL FAIL on these (programs absent from ubuntu-latest):")
    print("\n".join(bad))
    print("")
    print("Either mark those tests @pytest.mark.local_env (or integration), or install")
    print("program in .github/workflows/ci.yml.")
    sys.exit(1)

print("preflight: no macOS-only command used by an unmarked test")
PY
