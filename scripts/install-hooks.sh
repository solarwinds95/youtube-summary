#!/bin/sh
# install-hooks.sh — 在 clone 後執行一次，啟用 repo 內的 git hooks
#
# 為什麼 hooks 放在 repo 裡（scripts/hooks/）而不是 .git/hooks/：
#   .git/hooks/ 不進版本控制。放在那裡，clone 的人拿不到、開源時別人也拿不到，
#   而且路徑一旦被 core.hooksPath 指到本機某個目錄，這個 repo 就不再自足。
#
# 為什麼用**絕對路徑**（2026-12-09 實測）：
#   core.hooksPath 若是相對路徑（scripts/hooks），git 會用「當前工作樹」解析。
#   在 `git worktree add` 出來的工作樹裡，若該目錄尚未提交或不存在，
#   hook 全部不執行且無任何警告 —— 閘門靜默失效。
#   改成絕對路徑後，worktree 也會用主 repo 的 hooks（已實測）。
#   絕對路徑由這支腳本算出來，不寫死，所以換機器、換路徑都不需改檔。
set -eu

REPO="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$REPO" ]; then
  echo "錯誤：不在 git repo 內" >&2
  exit 1
fi

HOOKS_DIR="$REPO/scripts/hooks"
if [ ! -d "$HOOKS_DIR" ]; then
  echo "錯誤：找不到 $HOOKS_DIR" >&2
  exit 1
fi

chmod +x "$HOOKS_DIR"/* 2>/dev/null || true
git config core.hooksPath "$HOOKS_DIR"

echo "✅ 已安裝 git hooks"
echo "   core.hooksPath = $HOOKS_DIR"
echo "   （絕對路徑：worktree 也會使用同一組 hooks）"
echo ""
echo "已啟用的 hooks："
for f in "$HOOKS_DIR"/*; do
  [ -f "$f" ] && echo "   $(basename "$f")"
done
echo ""
echo "驗證（不動 HEAD、不建 commit）："
echo "   git hook run --ignore-missing pre-commit"
