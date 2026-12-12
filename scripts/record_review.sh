#!/bin/sh
# record_review.sh — H24 candidate（B3：審查者 run id 來源 + Gateway 軌跡驗證）。
# 由「審查者的 subagent run」在它自己的 exec 裡呼叫。
#
#   record_review.sh --tree <T> --implementer-run <I> --verdict PASS|FAIL [--reviewer-run <R>] [--note <文字>]
#
# 審查者 run id 來源：$OPENCLAW_RUN_ID 優先，其次 --reviewer-run；兩者都沒有 → 拒絕；兩者都有但不同 → 拒絕。
#
# 拒絕條件（任一即不寫入，exit 1；fail-closed）：
#   1) --tree 不是 40 位十六進位；verdict 不是 PASS/FAIL
#   2) R 或 I 不是合法、非 nil 的 UUID；R = I（自審）
#   3) git write-tree ≠ --tree（審查途中索引被改過）
#   4) R 或 I 在 Gateway 記錄中不存在，或其 sessionKey 不是 subagent
#   5) 無法歸因本次呼叫者：視窗內沒有進行中的呼叫、超過單頁、進行中的來源多於一組，或 audit 失敗
#   6) R 不是本次呼叫者（借用他人的 run id）
#   7) R 與 I 屬同一 session（同 session 自審）
#
# 呼叫者歸因（不是密碼學證明；殘餘風險見 GUARDRAIL-DESIGN.md）：
#   Gateway 在工具呼叫開始時寫入 tool.action.started，命令完成才寫 tool.action.finished（同一 toolCallId）。
#   本腳本正在呼叫者自己的 exec 裡執行，所以呼叫者的這次呼叫仍「進行中」。腳本以啟動時間 T0 為基準，
#   取 [T0-2 秒, T0] 內「已 started 且尚無 finished」的呼叫；只有恰好一組 (sessionKey, runId) 才採信，
#   且 sessionKey 必須是 subagent。視窗內尚無紀錄時重試（最多 4 次），因為 audit 寫入可能延遲。
#
# 寫入：$(git rev-parse --git-common-dir)/openclaw-reviews.jsonl（append-only，不在工作樹內，git add 碰不到）
set -u

fail() { echo "🛑 record_review: $*" >&2; exit 1; }

T0=$(python3 -c 'import time; print(int(time.time() * 1000))') || fail "無法取得目前時間"
WINDOW_MS=2000
SUBAGENT_RE='^agent:[^:]+:subagent:'
UUID_RE='^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
NIL=00000000-0000-0000-0000-000000000000

TREE=""; REV=""; IMPL=""; VERDICT=""; NOTE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --tree)            [ $# -ge 2 ] || fail "--tree 缺值";            TREE=$2;    shift 2 ;;
    --reviewer-run)    [ $# -ge 2 ] || fail "--reviewer-run 缺值";    REV=$2;     shift 2 ;;
    --implementer-run) [ $# -ge 2 ] || fail "--implementer-run 缺值"; IMPL=$2;    shift 2 ;;
    --verdict)         [ $# -ge 2 ] || fail "--verdict 缺值";         VERDICT=$2; shift 2 ;;
    --note)            [ $# -ge 2 ] || fail "--note 缺值";            NOTE=$2;    shift 2 ;;
    *) fail "未知參數：$1" ;;
  esac
done

case "$VERDICT" in PASS|FAIL) ;; *) fail "verdict 必須是 PASS 或 FAIL（收到：${VERDICT}）" ;; esac
printf '%s' "$TREE" | grep -Eq '^[0-9a-f]{40}$' || fail "--tree 必須是 40 位十六進位（收到：${TREE}）"
[ -n "$IMPL" ] || fail "缺少 --implementer-run"

ENV_RUN=${OPENCLAW_RUN_ID:-}
if [ -n "$ENV_RUN" ] && [ -n "$REV" ] && [ "$ENV_RUN" != "$REV" ]; then
  fail "OPENCLAW_RUN_ID=${ENV_RUN} 與 --reviewer-run=${REV} 不一致（只能有一個審查者 run id）"
fi
if [ -n "$ENV_RUN" ]; then REV=$ENV_RUN; REV_SRC=env
elif [ -n "$REV" ]; then REV_SRC=arg
else fail "缺少審查者 run id：請設定 OPENCLAW_RUN_ID，或由主代理以 --reviewer-run 傳入（sessions_spawn 回傳的 runId）"
fi
REV=$(printf '%s' "$REV" | tr 'A-F' 'a-f')
IMPL=$(printf '%s' "$IMPL" | tr 'A-F' 'a-f')

for v in "$REV" "$IMPL"; do
  printf '%s' "$v" | grep -Eq "$UUID_RE" || fail "run id 格式錯誤：$v"
  [ "$v" = "$NIL" ] && fail "不可為 nil UUID"
done
[ "$REV" = "$IMPL" ] && fail "審查者與實作者相同（自審）"

GD=$(git rev-parse --git-common-dir 2>/dev/null) || fail "不在 git repo 內"
GD=$(cd "$GD" 2>/dev/null && pwd -P) || fail "無法定位 git 目錄"
TOP=$(git rev-parse --show-toplevel 2>/dev/null) || fail "無法定位工作樹"

NOW=$(git write-tree 2>/dev/null) || fail "git write-tree 失敗"
[ "$NOW" = "$TREE" ] || fail "索引已變更（現在 ${NOW}，你審的是 ${TREE}）：請對目前內容重新審查"

# S2：決策與寫入交給 gateway_attribution.py 的 record 子命令
# （self_identity、run_session、判定與內建 python 寫入器已遷出）
python3 "$TOP/scripts/gateway_attribution.py" record \
  "$TREE" "$VERDICT" "$REV" "$IMPL" "$NOTE" "$GD/openclaw-reviews.jsonl"

