#!/usr/bin/env bash
# ci-local.sh — 用 CI 的條件在本機跑完 ci.yml 的五個步驟
#
# 驗證範圍：Python 依賴閉包（從 manifest 安裝）+ lint/typecheck/test/inventory/build。
# 不涵蓋：系統工具（ffmpeg/poppler/opencc/yt-dlp）的安裝與版本差異。
# 這些由 .github/workflows/ci.yml 的 System dependencies 步驟處理，
# 本腳本只檢查它們存在，不檢查版本。
#
# 用法：
#   scripts/ci-local.sh                  # 驗目前工作區（含未提交改動）
#   scripts/ci-local.sh --head           # 只驗 HEAD（忽略未提交改動）
#   scripts/ci-local.sh --base <ref>     # 驗 <ref> 與目前工作區，兩者都跑，報告回歸
#
# 輸出：印出結果表，並寫一份 CI-LOCAL-<sha>-<mode>.md 到 --out 目錄
#
# 退出碼：0 = 全綠；1 = 有紅；2 = 環境問題（找不到 python3.12 等）

set -uo pipefail

MODE="worktree"
BASE_REF=""
OUT_DIR=""
PYTHON_BIN="${CI_LOCAL_PYTHON:-}"

while [ $# -gt 0 ]; do
  case "$1" in
    --head)   MODE="head"; shift ;;
    --base)   MODE="base"; BASE_REF="$2"; shift 2 ;;
    --out)    OUT_DIR="$2"; shift 2 ;;
    --python) PYTHON_BIN="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) echo "未知參數：$1" >&2; exit 2 ;;
  esac
done

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"
if [ -z "$REPO_ROOT" ]; then
  echo "✗ 不在 git repo 內。請在 repo 目錄下執行。" >&2
  exit 2
fi
cd "$REPO_ROOT"
REPO_NAME="$(basename "$REPO_ROOT")"
HEAD_SHA="$(git rev-parse --short HEAD)"

if [ -z "$PYTHON_BIN" ]; then
  for cand in /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12 python3.12; do
    if command -v "$cand" >/dev/null 2>&1; then PYTHON_BIN="$cand"; break; fi
  done
fi
if [ -z "$PYTHON_BIN" ] || ! "$PYTHON_BIN" -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)' 2>/dev/null; then
  echo "✗ 找不到 Python 3.12（CI 使用 3.12）。用 --python 指定，或設 CI_LOCAL_PYTHON。" >&2
  echo "  目前找到：${PYTHON_BIN:-無}" >&2
  exit 2
fi

MISSING_TOOLS=""
for tool in ffmpeg ffprobe yt-dlp pdftotext opencc; do
  command -v "$tool" >/dev/null 2>&1 || MISSING_TOOLS="$MISSING_TOOLS $tool"
done
if [ -n "$MISSING_TOOLS" ]; then
  echo "✗ 缺系統工具：$MISSING_TOOLS" >&2
  echo "  CI runner 用 apt 安裝這些；本機缺了請先裝。" >&2
  echo "  本機沒有時 pytest 會有數十條 FileNotFoundError，不代表程式錯。" >&2
  exit 2
fi

if [ -z "$OUT_DIR" ]; then
  WS="${OPENCLAW_WORKSPACE:-$HOME/.openclaw/workspace}"
  OUT_DIR="$WS/.scratch/$REPO_NAME"
fi
mkdir -p "$OUT_DIR"

WORK_BASE="${TMPDIR:-/tmp}/ci-local-$REPO_NAME-$$"

# 規格 B1：於主 repo 內抽 inventory 基線（cwd = $REPO_ROOT，已於 :43 cd 進來）
mkdir -p "$WORK_BASE"
INV_REF="${GATE_BASE_REF:-origin/master}"
INV_SHA="$(git rev-parse --verify -q "$INV_REF^{commit}" 2>/dev/null)"
if [ -n "$INV_SHA" ] && git show "$INV_SHA:tests/inventory.txt" > "$WORK_BASE/base-inventory.txt" 2>/dev/null; then
  BASE_INV_FILE="$WORK_BASE/base-inventory.txt"
  echo "inventory 基線：$INV_REF @ ${INV_SHA:0:7}"
else
  BASE_INV_FILE=""
  echo "inventory 基線：無"
fi

cleanup() {
  if [ "${STATUS:-0}" -ne 0 ]; then dump_logs; fi
  [ -n "${KEEP_WORK:-}" ] || rm -rf "$WORK_BASE";
}
trap cleanup EXIT

dump_logs() {
  local log_dir="$OUT_DIR/ci-local-logs-$HEAD_SHA-$MODE"
  mkdir -p "$log_dir" || return 0
  local copied=0 f pattern
  for pattern in install-*.log ruff-*.log mypy-*.log pytest-*.log build-*.log inventory-*.log; do
    for f in "$WORK_BASE"/$pattern; do
      [ -e "$f" ] || continue
      cp "$f" "$log_dir/" 2>/dev/null || continue
      echo "=== $(basename "$f") (最後 20 行) ===" >&2
      tail -n 20 "$f" >&2
      copied=$((copied + 1))
    done
  done
  [ "$copied" -gt 0 ] && echo "log 已保留至：$log_dir" >&2 || true
}

make_candidate() {
  local dir="$WORK_BASE/$1" kind="$2" ref="${3:-HEAD}"
  mkdir -p "$dir" || return 1
  git archive "$ref" | tar -x -C "$dir" || return 1
  if [ "$kind" = "worktree" ]; then
    # git apply 必須在「是 repo 的目錄」裡跑。$dir 在 $TMPDIR 下、不是 repo，
    # 沒有 init 時 git 會往上找父層 repo，找不到就靜默失敗（--allow-empty 讓
    # 它 rc=0）。2026-12-08 實際踩到：副本的 render_common.py 還是舊版，
    # ci-local 卻報 pytest FAIL——驗的是一個沒有套用改動的 HEAD。
    ( cd "$dir" && git init -q . ) || return 1
    git diff HEAD --binary | ( cd "$dir" && git apply --allow-empty - ) || return 1
    # 確認改動真的進去了：至少一個被改的檔內容要與工作區一致
    local first_changed
    first_changed="$(git diff --name-only HEAD | head -1)"
    if [ -n "$first_changed" ]; then
      if ! cmp -s "$dir/$first_changed" "$first_changed"; then
        echo "✗ 工作區改動套用失敗：$first_changed 在副本裡仍與工作區不同" >&2
        return 1
      fi
    fi
    git ls-files --others --exclude-standard -z | while IFS= read -r -d '' f; do
      mkdir -p "$dir/$(dirname "$f")"
      cp "$f" "$dir/$f"
    done
  fi
}

run_checks() {
  local dir="$1" label="$2"
  local out=""
  cd "$dir" || return 1

  "$PYTHON_BIN" -m venv .venv >/dev/null 2>&1 || { echo "$label|venv|FAIL"; return 1; }
  if ! .venv/bin/pip -q install --upgrade pip >/dev/null 2>&1 \
     || ! .venv/bin/pip -q install -e ".[test]" >"$WORK_BASE/install-$label.log" 2>&1; then
    echo "$label|install|FAIL"
    echo "  log: $WORK_BASE/install-$label.log" >&2
    return 1
  fi
  out="$label|install|PASS"$'\n'

  if .venv/bin/ruff check . >"$WORK_BASE/ruff-$label.log" 2>&1; then
    out+="$label|ruff|PASS"$'\n'
  else
    out+="$label|ruff|FAIL"$'\n'
  fi

  if .venv/bin/mypy src >"$WORK_BASE/mypy-$label.log" 2>&1; then
    out+="$label|mypy|PASS"$'\n'
  else
    out+="$label|mypy|FAIL"$'\n'
  fi

  if .venv/bin/pytest -q -m "not local_env and not integration" >"$WORK_BASE/pytest-$label.log" 2>&1; then
    out+="$label|pytest|PASS"$'\n'
  else
    out+="$label|pytest|FAIL"$'\n'
  fi

  # 規格 B2：兩分支，無 SKIP。--base-inventory 僅傳檔案基線，不帶 --base / --expect-total。
  if [ -n "$BASE_INV_FILE" ]; then
    if .venv/bin/python scripts/check_test_name_regression.py --base-inventory "$BASE_INV_FILE" >"$WORK_BASE/inventory-$label.log" 2>&1; then
      out+="$label|inventory|PASS"$'\n'
    else
      out+="$label|inventory|FAIL"$'\n'
    fi
  else
    echo "✗ 無基線可用：origin/master 不存在，或 GATE_BASE_REF 指向不存在的 ref。請 git fetch origin，或設 GATE_BASE_REF" >&2
    out+="$label|inventory|FAIL"$'\n'
  fi

  if .venv/bin/pip wheel . --no-deps -w dist >"$WORK_BASE/build-$label.log" 2>&1; then
    out+="$label|build|PASS"$'\n'
  else
    out+="$label|build|FAIL"$'\n'
  fi

  printf '%s' "$out"
  cd "$REPO_ROOT" || true
}

echo "repo    : $REPO_ROOT"
echo "HEAD    : $HEAD_SHA"
echo "python  : $PYTHON_BIN ($("$PYTHON_BIN" -V 2>&1))"
echo "mode    : $MODE"
echo

ALL_RESULTS=""
STATUS=0

case "$MODE" in
  head)
    make_candidate head archive || { echo "✗ 建候選失敗" >&2; exit 2; }
    ALL_RESULTS="$(run_checks "$WORK_BASE/head" head)" || STATUS=1
    ;;
  worktree)
    DIRTY=$(git status --porcelain | wc -l | tr -d ' ')
    [ "$DIRTY" != "0" ] && { echo "注意：工作區有 $DIRTY 個未提交改動，會一併納入驗證。"; echo; }
    make_candidate wt worktree || { echo "✗ 建候選失敗（工作區改動無法套用）" >&2; exit 2; }
    ALL_RESULTS="$(run_checks "$WORK_BASE/wt" worktree)" || STATUS=1
    ;;
  base)
    make_candidate base archive "$BASE_REF" || { echo "✗ 建基準失敗" >&2; exit 2; }
    make_candidate wt worktree || { echo "✗ 建候選失敗" >&2; exit 2; }
    R1="$(run_checks "$WORK_BASE/base" "base@$BASE_REF")"
    R2="$(run_checks "$WORK_BASE/wt" worktree)"
    ALL_RESULTS="$R1"$'\n'"$R2"
    echo "$R1$R2" | grep -q '|FAIL' && STATUS=1 || true
    ;;
esac

echo "$ALL_RESULTS" | grep -q '|FAIL' && STATUS=1 || true

echo
echo "──────── 結果 ────────"
printf '%s' "$ALL_RESULTS" | grep -v '^$'

REPORT="$OUT_DIR/CI-LOCAL-$HEAD_SHA-$MODE.md"
{
  echo "# CI-LOCAL — $REPO_NAME"
  echo
  echo "- 時間：$(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo "- repo：\`$REPO_ROOT\`"
  echo "- HEAD：\`$HEAD_SHA\`"
  echo "- 模式：\`$MODE\`${BASE_REF:+（base=${BASE_REF}）}"
  echo "- Python：\`$("$PYTHON_BIN" -V 2>&1)\`"
  echo "- 未提交改動數：\`$(git status --porcelain | wc -l | tr -d ' ')\`"
  echo
  echo "| 候選 | 步驟 | 判定 |"
  echo "|---|---|---|"
  printf '%s' "$ALL_RESULTS" | grep -v '^$' | while IFS='|' read -r a b c; do
    echo "| $a | $b | $c |"
  done
  echo
  if [ "$STATUS" -eq 0 ]; then echo "**判定：全綠**"; else echo "**判定：有紅（不可 commit）**"; fi
  echo
  echo '```bash'
  echo "scripts/ci-local.sh --$MODE"
  echo '```'
} > "$REPORT"

echo
echo "報告：$REPORT"
if [ "$STATUS" -eq 0 ]; then echo "✅ CI-LOCAL 全綠"; else echo "❌ CI-LOCAL 有紅"; fi
exit "$STATUS"
